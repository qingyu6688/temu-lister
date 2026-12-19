//! 管理 Python 后端进程，按行收发 JSON。

use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    path::Path,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        Arc, Mutex, MutexGuard, PoisonError,
        atomic::{AtomicU64, Ordering},
    },
    time::{Duration, Instant},
};

use serde_json::{Value, json};
use tokio::sync::oneshot;

/// 关闭窗口后等后端收尾的最长时间
const EXIT_TIMEOUT: Duration = Duration::from_secs(12);
const EXIT_POLL_INTERVAL: Duration = Duration::from_millis(50);

type Pending = Arc<Mutex<HashMap<u64, oneshot::Sender<Value>>>>;

#[derive(Debug, thiserror::Error)]
pub enum BackendError {
    #[error("后端已停止，请重新打开软件")]
    Stopped,
    #[error("{0}")]
    Rejected(String),
}

/// 正在运行的后端进程。
pub struct Backend {
    stdin: Mutex<Option<ChildStdin>>,
    child: Mutex<Child>,
    pending: Pending,
    next_id: AtomicU64,
}

impl Backend {
    /// 启动后端，并开一个线程读取它的响应。
    pub fn start(program: &Path, args: &[&str], cwd: &Path) -> std::io::Result<Self> {
        let mut command = Command::new(program);
        command
            .args(args)
            .current_dir(cwd)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(if cfg!(debug_assertions) {
                Stdio::inherit()
            } else {
                Stdio::null()
            });
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            // 不弹出黑色命令行窗口
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = command.spawn()?;
        let stdin = child.stdin.take();
        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| std::io::Error::other("拿不到后端的输出"))?;

        let pending = Pending::default();
        let readers = Arc::clone(&pending);
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                let Ok(response) = serde_json::from_str::<Value>(&line) else {
                    continue;
                };
                let sender = response["id"]
                    .as_u64()
                    .and_then(|id| lock(&readers).remove(&id));
                if let Some(sender) = sender {
                    // 接收端已取消时不用处理
                    let _ = sender.send(response);
                }
            }
            // 进程退出：丢掉所有发送端，等待中的调用会立刻收到「已停止」
            lock(&readers).clear();
        });

        Ok(Self {
            stdin: Mutex::new(stdin),
            child: Mutex::new(child),
            pending,
            next_id: AtomicU64::new(1),
        })
    }

    /// 调用后端方法并等待结果。
    pub async fn call(&self, method: &str, params: Value) -> Result<Value, BackendError> {
        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        let (sender, receiver) = oneshot::channel();
        lock(&self.pending).insert(id, sender);
        if self
            .write_line(&json!({ "id": id, "method": method, "params": params }))
            .is_err()
        {
            lock(&self.pending).remove(&id);
            return Err(BackendError::Stopped);
        }
        let mut response = receiver.await.map_err(|_| BackendError::Stopped)?;
        if response["ok"] == true {
            return Ok(response["result"].take());
        }
        let message = response["error"].as_str().unwrap_or("操作失败");
        Err(BackendError::Rejected(message.to_owned()))
    }

    /// 关闭输入让后端自行退出，超时再强制结束。
    pub fn stop(&self) {
        lock(&self.stdin).take();
        let mut child = lock(&self.child);
        let deadline = Instant::now() + EXIT_TIMEOUT;
        while Instant::now() < deadline {
            if !matches!(child.try_wait(), Ok(None)) {
                return;
            }
            std::thread::sleep(EXIT_POLL_INTERVAL);
        }
        if let Err(error) = child.kill() {
            eprintln!("结束后端进程失败：{error}");
        }
    }

    fn write_line(&self, request: &Value) -> std::io::Result<()> {
        let mut guard = lock(&self.stdin);
        let stdin = guard
            .as_mut()
            .ok_or_else(|| std::io::Error::other("后端输入已关闭"))?;
        stdin.write_all(format!("{request}\n").as_bytes())?;
        stdin.flush()
    }
}

/// 某个线程 panic 后锁会中毒，这里的数据不会因此损坏，继续使用即可。
fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

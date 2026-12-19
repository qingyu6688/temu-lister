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

type Reply = Result<Value, BackendError>;

#[derive(Clone, Debug, thiserror::Error)]
pub enum BackendError {
    #[error("后端已停止，请重新打开软件。如有发布任务，请先回查结果")]
    Stopped,
    #[error("后端通信异常，请重新打开软件。如有发布任务，请先回查结果，避免重复提交")]
    Communication,
    #[error("{0}")]
    Rejected(String),
}

#[derive(Default)]
struct Pending {
    requests: HashMap<u64, oneshot::Sender<Reply>>,
    failure: Option<BackendError>,
}

impl Pending {
    fn register(&mut self, id: u64) -> Result<oneshot::Receiver<Reply>, BackendError> {
        if let Some(error) = &self.failure {
            return Err(error.clone());
        }
        let (sender, receiver) = oneshot::channel();
        self.requests.insert(id, sender);
        Ok(receiver)
    }

    fn close(&mut self, error: BackendError) {
        // 记录故障和清空等待列表必须在同一把锁内，避免读线程退出后又加入新请求。
        let reason = self.failure.get_or_insert(error);
        for (_, sender) in self.requests.drain() {
            let _ = sender.send(Err(reason.clone()));
        }
    }
}

fn parse_response(line: &str) -> Option<(u64, Reply)> {
    let mut response: Value = serde_json::from_str(line).ok()?;
    let id = response.get("id")?.as_u64()?;
    let reply = if response.get("ok")?.as_bool()? {
        Ok(response.get_mut("result")?.take())
    } else {
        let message = response.get("error")?.as_str()?.trim();
        if message.is_empty() {
            return None;
        }
        Err(BackendError::Rejected(message.to_owned()))
    };
    Some((id, reply))
}

fn read_responses(mut reader: impl BufRead, pending: &Mutex<Pending>) {
    let mut line = String::new();
    let reason = loop {
        line.clear();
        match reader.read_line(&mut line) {
            Ok(0) => break BackendError::Stopped,
            Ok(_) if line.ends_with('\n') => {}
            _ => break BackendError::Communication,
        }
        let Some((id, reply)) = parse_response(&line) else {
            break BackendError::Communication;
        };
        let Some(sender) = lock(pending).requests.remove(&id) else {
            break BackendError::Communication;
        };
        // 调用方可能已经取消等待。无论结果如何，都不能重放已发出的请求。
        let _ = sender.send(reply);
    };
    lock(pending).close(reason);
}

/// 正在运行的后端进程。
pub struct Backend {
    stdin: Mutex<Option<ChildStdin>>,
    child: Mutex<Child>,
    pending: Arc<Mutex<Pending>>,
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

        let pending = Arc::new(Mutex::new(Pending::default()));
        let readers = Arc::clone(&pending);
        std::thread::spawn(move || read_responses(BufReader::new(stdout), &readers));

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
        let request = json!({ "id": id, "method": method, "params": params });
        let receiver = self.write_line(id, &request)?;
        receiver.await.map_err(|_| BackendError::Stopped)?
    }

    /// 关闭输入让后端自行退出，超时再强制结束。
    pub fn stop(&self) {
        lock(&self.pending).close(BackendError::Stopped);
        let mut child = lock(&self.child);
        let deadline = Instant::now() + EXIT_TIMEOUT;
        while Instant::now() < deadline {
            // 写入可能在等后端读取管道，关窗时不能为等这把锁错过退出期限。
            if let Ok(mut stdin) = self.stdin.try_lock() {
                stdin.take();
            }
            if !matches!(child.try_wait(), Ok(None)) {
                return;
            }
            std::thread::sleep(EXIT_POLL_INTERVAL);
        }
        if let Err(error) = child.kill() {
            eprintln!("结束后端进程失败：{error}");
        }
    }

    fn write_line(
        &self,
        id: u64,
        request: &Value,
    ) -> Result<oneshot::Receiver<Reply>, BackendError> {
        let mut guard = lock(&self.stdin);
        let stdin = guard.as_mut().ok_or(BackendError::Stopped)?;
        let receiver = lock(&self.pending).register(id)?;
        if stdin
            .write_all(format!("{request}\n").as_bytes())
            .and_then(|()| stdin.flush())
            .is_err()
        {
            // 写入可能只完成了一部分，后续请求不能接在破损的 JSON 后面。
            lock(&self.pending).close(BackendError::Communication);
            guard.take();
            return Err(BackendError::Communication);
        }
        Ok(receiver)
    }
}

/// 某个线程 panic 后锁会中毒，这里的数据不会因此损坏，继续使用即可。
fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn valid_replies_can_arrive_out_of_order() {
        let pending = Mutex::new(Pending::default());
        let mut first = lock(&pending).register(1).unwrap();
        let mut second = lock(&pending).register(2).unwrap();
        let mut third = lock(&pending).register(3).unwrap();
        let replies = concat!(
            "{\"id\":2,\"ok\":false,\"error\":\"店铺不一致\"}\n",
            "{\"id\":3,\"ok\":true,\"result\":null}\r\n",
            "{\"id\":1,\"ok\":true,\"result\":{\"count\":2}}\n",
        );
        read_responses(replies.as_bytes(), &pending);
        assert_eq!(first.try_recv().unwrap().unwrap(), json!({"count":2}));
        assert!(matches!(
            second.try_recv(),
            Ok(Err(BackendError::Rejected(message))) if message == "店铺不一致"
        ));
        assert_eq!(third.try_recv().unwrap().unwrap(), Value::Null);
    }

    #[test]
    fn damaged_stream_fails_all_waiters_and_blocks_new_calls() {
        let invalid_lines: &[&[u8]] = &[
            b"{invalid}\n",
            b"\xff\n",
            b"{\"ok\":true,\"result\":1}\n",
            b"{\"id\":1,\"ok\":true}\n",
            b"{\"id\":1,\"ok\":false,\"error\":null}\n",
            b"{\"id\":1,\"ok\":\"true\",\"result\":1}\n",
            b"{\"id\":99,\"ok\":true,\"result\":1}\n",
            b"{\"id\":1,\"ok\":true,\"result\":1}",
        ];
        for line in invalid_lines {
            let pending = Mutex::new(Pending::default());
            let mut first = lock(&pending).register(1).unwrap();
            let mut second = lock(&pending).register(2).unwrap();
            read_responses(*line, &pending);
            assert!(matches!(
                first.try_recv(),
                Ok(Err(BackendError::Communication))
            ));
            assert!(matches!(
                second.try_recv(),
                Ok(Err(BackendError::Communication))
            ));
            let mut state = lock(&pending);
            assert!(state.requests.is_empty());
            assert!(matches!(
                state.register(3),
                Err(BackendError::Communication)
            ));
        }
    }

    #[test]
    fn eof_clears_waiters_after_a_cancelled_call() {
        let pending = Mutex::new(Pending::default());
        drop(lock(&pending).register(1).unwrap());
        let mut remaining = lock(&pending).register(2).unwrap();
        read_responses(&b"{\"id\":1,\"ok\":true,\"result\":null}\n"[..], &pending);
        assert!(matches!(
            remaining.try_recv(),
            Ok(Err(BackendError::Stopped))
        ));
        assert!(matches!(
            lock(&pending).register(3),
            Err(BackendError::Stopped)
        ));
    }
}

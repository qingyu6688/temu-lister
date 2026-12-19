import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import path from "node:path";
import process from "node:process";
import { createInterface } from "node:readline";

import type { Plugin } from "vite";

const ROOT = path.resolve(import.meta.dirname, "..");
const MAX_BODY_BYTES = 1024 * 1024;

/**
 * 浏览器调试用：启动和桌面版相同的 Python 后端，通过 /__rpc 转发。
 * 只在 `vite dev` 时生效，数据放在仓库的 .dev-data，不碰正式数据。
 */
export function devBackend(): Plugin {
  return {
    name: "lister-dev-backend",
    apply: "serve",
    configureServer(server) {
      // tauri dev 有自己的后端进程，这里等到浏览器真的调用时才启动
      let child: ChildProcessWithoutNullStreams | null = null;
      let nextId = 1;
      const pending = new Map<number, (line: string) => void>();

      const ensureChild = () => {
        if (child) return child;
        const python =
          process.env.LISTER_PYTHON ?? path.join(ROOT, "backend/.venv/Scripts/python.exe");
        const started = spawn(python, ["-m", "lister"], {
          cwd: path.join(ROOT, "backend"),
          env: {
            ...process.env,
            LISTER_DATA_DIR: process.env.LISTER_DATA_DIR ?? path.join(ROOT, ".dev-data"),
          },
        });
        const fail = () => {
          child = null;
          for (const resolve of pending.values()) {
            resolve(JSON.stringify({ ok: false, error: "后端进程已退出，请查看终端" }));
          }
          pending.clear();
        };
        createInterface({ input: started.stdout }).on("line", (line) => {
          const { id } = JSON.parse(line) as { id: number };
          pending.get(id)?.(line);
          pending.delete(id);
        });
        started.stderr.on("data", (chunk: Buffer) => {
          server.config.logger.error(chunk.toString("utf8").trimEnd());
        });
        started.on("error", fail);
        started.on("exit", fail);
        child = started;
        return started;
      };

      server.httpServer?.on("close", () => child?.stdin.end());

      server.middlewares.use("/__rpc", (req, res) => {
        // 自定义请求头会触发跨域预检，其他网页没法借浏览器调用本机后端
        if (req.method !== "POST" || req.headers["x-lister-dev"] !== "1") {
          res.statusCode = 403;
          res.end();
          return;
        }
        const chunks: Buffer[] = [];
        let size = 0;
        req.on("data", (chunk: Buffer) => {
          size += chunk.length;
          if (size > MAX_BODY_BYTES) req.destroy();
          else chunks.push(chunk);
        });
        req.on("end", () => {
          const id = nextId++;
          const body = JSON.parse(Buffer.concat(chunks).toString("utf8")) as object;
          pending.set(id, (line) => {
            res.setHeader("Content-Type", "application/json; charset=utf-8");
            res.end(line);
          });
          ensureChild().stdin.write(`${JSON.stringify({ ...body, id })}\n`);
        });
      });
    },
  };
}

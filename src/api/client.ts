import { invoke, isTauri } from "@tauri-apps/api/core";

interface RpcResponse<T> {
  ok: boolean;
  result?: T;
  error?: string;
}

/** 桌面版走 Tauri，浏览器调试走 Vite 转发，两边是同一个 Python 后端。 */
export async function call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  if (isTauri()) return invoke<T>("rpc", { method, params });

  const response = await fetch("/__rpc", {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-lister-dev": "1" },
    body: JSON.stringify({ method, params }),
  });
  if (!response.ok) throw new Error("调试后端没有响应");
  const data = (await response.json()) as RpcResponse<T>;
  if (!data.ok) throw new Error(data.error ?? "操作失败");
  return data.result as T;
}

import { cancelBatch, readBatch, startBatch } from "@/api/batch";
import type { BatchKind, BatchReply, BatchResults, CheckStatus } from "@/types/batch";

const CHECK_INTERVAL_MS = 150;
const RETRY_LIMIT = 3;

function delay(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, CHECK_INTERVAL_MS));
}

/** 进度请求可能迟到，不能让用户的取消排在它后面。 */
async function nextStatus<K extends BatchKind>(
  job: BatchReply<K>,
  signal: AbortSignal,
  retrying: boolean,
): Promise<BatchReply<K>> {
  const id = job.jobId;
  if (job.phase === "writing" || job.state === "cancelling") {
    await delay();
    return readBatch<K>(id);
  }
  if (signal.aborted) {
    if (retrying) await delay();
    return cancelBatch<K>(id);
  }
  let interrupt: () => void;
  const aborted = new Promise<null>((resolve) => {
    interrupt = () => resolve(null);
  });
  const stop = (): void => interrupt();
  signal.addEventListener("abort", stop, { once: true });
  try {
    await Promise.race([delay(), aborted]);
    if (!signal.aborted) {
      const next = await Promise.race([readBatch<K>(id), aborted]);
      if (next) return next;
    }
    return cancelBatch<K>(id);
  } finally {
    signal.removeEventListener("abort", stop);
  }
}

function resultOf<K extends BatchKind>(
  reply: BatchReply<K>,
  ids: number[],
  cancelled: boolean,
): BatchResults[K] | null {
  if (reply.state === "failed") throw new Error(reply.error || "批量校验失败，请重新核对");
  // 已经写入的导出文件需要告知用户。迟到的确认页或预览则不再打开。
  if (reply.state === "cancelled" || (cancelled && reply.kind !== "export")) return null;
  const result = reply.result;
  if (reply.state !== "completed" || !result || reply.done !== reply.total) {
    throw new Error("校验结果不完整，请重新核对");
  }
  const rows = Array.isArray(result) ? result : "items" in result ? result.items : null;
  if (reply.kind === "export") {
    if (!("path" in result) || !result.path) throw new Error("无法确认导出位置，请检查目标文件。");
  } else if (
    !rows ||
    rows.length !== ids.length ||
    rows.some((row, index) => row.id !== ids[index])
  ) {
    throw new Error("返回的商品和本次勾选不一致，请重新核对");
  }
  return result;
}

function lostContact(kind: BatchKind): Error {
  return new Error(
    kind === "export"
      ? "无法确认导出状态，请先检查目标文件。"
      : "无法读取校验状态，请检查程序后重试。本次不会提交发布。",
  );
}

export async function runBatch<K extends BatchKind>(
  kind: K,
  ids: number[],
  path: string,
  signal: AbortSignal,
  update: (next: CheckStatus) => void,
  resumeBatchId?: number,
): Promise<BatchResults[K] | null> {
  if (signal.aborted) return null;
  let job = await startBatch(kind, ids, path, resumeBatchId);
  const id = job.jobId;
  let failures = 0;
  let recovering = false;
  while (true) {
    if (!id || job.jobId !== id || job.kind !== kind || job.total !== ids.length) {
      throw new Error("校验范围已变化，请重新选择商品");
    }
    if (job.state !== "running" && job.state !== "cancelling") {
      const result = resultOf(job, ids, signal.aborted);
      if (
        result &&
        kind === "plan" &&
        (!("items" in result) || result.resumeBatchId !== resumeBatchId)
      ) {
        throw new Error("发布批次和本次核对不一致，请刷新后重试。");
      }
      return result;
    }
    const stopping = signal.aborted && job.state === "running" && job.phase !== "writing";
    update(stopping ? { ...job, state: "cancelling" } : job);
    try {
      job = await nextStatus(job, signal, failures > 0);
      failures = 0;
    } catch {
      // 只恢复原任务的查询，不能因通信错误重新启动或重复导出。
      if (++failures < RETRY_LIMIT) continue;
      if (recovering || job.phase === "writing") throw lostContact(kind);
      recovering = true;
      failures = 0;
      try {
        job = await cancelBatch<K>(id);
      } catch {
        throw lostContact(kind);
      }
    }
  }
}

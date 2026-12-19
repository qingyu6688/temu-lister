import type { BatchKind, BatchReply } from "@/types/batch";

import { call } from "./client";

export const startBatch = <K extends BatchKind>(
  kind: K,
  ids: number[],
  path: string,
  resumeBatchId?: number,
): Promise<BatchReply<K>> =>
  call("batch.start", {
    kind,
    ids,
    path,
    ...(resumeBatchId === undefined ? {} : { resumeBatchId }),
  });

export const readBatch = <K extends BatchKind>(jobId: string): Promise<BatchReply<K>> =>
  call("batch.status", { jobId });

export const cancelBatch = <K extends BatchKind>(jobId: string): Promise<BatchReply<K>> =>
  call("batch.cancel", { jobId });

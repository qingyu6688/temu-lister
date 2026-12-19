import { useEffect, useRef, useState } from "react";

import { showInfo } from "@/stores/toast";
import type { BatchKind, BatchResults, CheckStatus } from "@/types/batch";
import { runBatch } from "@/utils/runBatch";

export function useBatchCheck() {
  const active = useRef<AbortController | null>(null);
  const [progress, setProgress] = useState<CheckStatus | null>(null);

  useEffect(
    () => () => {
      active.current?.abort();
      active.current = null;
    },
    [],
  );

  const cancel = (): void => {
    if (progress?.phase === "writing") return;
    active.current?.abort();
    setProgress((old) => old && { ...old, state: "cancelling" });
  };

  async function run<K extends BatchKind>(
    kind: K,
    ids: number[],
    path = "",
    resumeBatchId?: number,
  ): Promise<BatchResults[K] | null> {
    if (active.current) return null;
    const controller = new AbortController();
    active.current = controller;
    setProgress({
      jobId: "",
      kind,
      total: ids.length,
      done: 0,
      issues: 0,
      state: "running",
      phase: "checking",
    });
    try {
      const result = await runBatch(
        kind,
        ids,
        path,
        controller.signal,
        (next) => {
          if (active.current === controller) setProgress(next);
        },
        resumeBatchId,
      );
      if (active.current !== controller) return null;
      if (!result)
        showInfo(
          resumeBatchId
            ? "已取消核对，未开始款保持不变"
            : kind === "export"
              ? "已取消导出，目标文件未改动"
              : "已取消校验，保留本次勾选",
        );
      return result;
    } finally {
      if (active.current === controller) {
        active.current = null;
        setProgress(null);
      }
    }
  }
  return { run, progress, cancel };
}

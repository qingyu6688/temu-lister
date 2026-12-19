import { useCallback, useEffect, useRef, useState } from "react";

import { cancelTitles, readTitles, startTitles } from "@/api/titleJobs";
import { showError } from "@/stores/toast";
import type { TitleJob } from "@/types/titleJobs";
import { messageOf } from "@/utils/errors";
import { checkTitleProgress } from "@/utils/titleJobs";

const POLL_MS = 500;

function active(job: TitleJob): boolean {
  return job.state === "running" || job.state === "cancelling";
}

/** 开始生成只由确认按钮触发。读取失败后保留原任务编号，不重放付费请求。 */
export function useTitleJob(planId: string, ids: number[]) {
  const [job, setJob] = useState<TitleJob | null>(null);
  const [error, setError] = useState("");
  const [started, setStarted] = useState(false);
  const [stopping, setStopping] = useState(false);
  const submitted = useRef(false);
  const stopRequested = useRef(false);
  const current = useRef<TitleJob | null>(null);
  const revision = useRef(0);

  useEffect(
    () => () => {
      revision.current++;
      const pending = current.current;
      if (pending?.state === "running" && !stopRequested.current) {
        void cancelTitles(pending.jobId).catch(showError);
      }
    },
    [],
  );

  const accept = useCallback(
    (next: TitleJob, previous?: TitleJob): void => {
      checkTitleProgress(next, ids, previous);
      current.current = next;
      setJob(next);
      setError("");
    },
    [ids],
  );

  const update = useCallback(
    async (pending: TitleJob, cancel: boolean): Promise<void> => {
      // 正在发取消指令时，旧轮询计时器即使已到期也不能抢占取消回执。
      if (!cancel && stopRequested.current && pending.state === "running") return;
      const seq = ++revision.current;
      try {
        const result = await (cancel ? cancelTitles : readTitles)(pending.jobId);
        if (cancel && result.state === "running") throw new Error("服务尚未确认停止，请刷新进度。");
        if (seq === revision.current) accept(result, pending);
      } catch (cause) {
        if (seq !== revision.current) return;
        setError((cancel ? "无法确认是否已停止。" : "进度读取失败。") + messageOf(cause));
        stopRequested.current = false;
        setStopping(false);
      }
    },
    [accept],
  );

  const start = async (): Promise<void> => {
    if (submitted.current || !ids.length) return;
    submitted.current = true;
    setStarted(true);
    const seq = ++revision.current;
    try {
      const next = await startTitles(planId, ids);
      if (seq !== revision.current) {
        if (next.state === "running") await cancelTitles(next.jobId);
        return;
      }
      accept(next);
      if (stopRequested.current && next.state === "running") await update(next, true);
    } catch (cause) {
      if (seq === revision.current) setError(messageOf(cause) + " 请核对服务记录，避免重复计费。");
    }
  };

  const cancel = (): void => {
    if (stopRequested.current) return;
    setStopping(true);
    stopRequested.current = true;
    const pending = current.current;
    if (pending?.state === "running") void update(pending, true);
  };

  // 取消请求不能被较早发出的状态查询覆盖。
  const running = job ? active(job) : started && !error;
  const cancelling = stopping || job?.state === "cancelling";
  useEffect(() => {
    if (!job || !active(job) || error || (stopping && job.state === "running")) return;
    const timer = setTimeout(() => void update(job, false), POLL_MS);
    return () => clearTimeout(timer);
  }, [job, error, stopping, update]);

  const refresh = (): void => {
    if (job) void update(job, false);
  };

  return { job, error, started, running, cancelling, start, cancel, refresh };
}

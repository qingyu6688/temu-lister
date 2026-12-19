import { XIcon } from "@phosphor-icons/react";
import { useEffect } from "react";

import { Button } from "@/components/ui/Button";
import { usePublishStore } from "@/stores/publish";
import type { QueueState } from "@/types";

/** 发布进度，浮在所有页面上方，切换页面也能看到和停止。 */
export function QueueBar() {
  const { queue, stop, watch, dismiss } = usePublishStore();

  useEffect(() => {
    // 界面刷新后，如果后端还在发布，接着显示进度
    void watch();
  }, [watch]);

  if (!queue) return null;
  const percent = queue.total === 0 ? 0 : (queue.done / queue.total) * 100;

  return (
    <section
      aria-label="发布进度"
      aria-live="polite"
      className="glass-strong fixed bottom-6 left-1/2 z-bar w-[560px] -translate-x-1/2 overflow-hidden rounded-3xl px-5 py-3"
    >
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold text-ink">{titleOf(queue)}</p>
          <p className="truncate text-muted" title={queue.note}>
            {queue.note || summaryOf(queue)}
          </p>
        </div>
        {queue.running ? (
          <Button disabled={queue.stopping} onClick={() => void stop()}>
            {queue.stopping ? "等待当前这款" : "停止"}
          </Button>
        ) : (
          <Button variant="ghost" square aria-label="关闭进度" onClick={dismiss}>
            <XIcon size={15} />
          </Button>
        )}
      </div>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={queue.total}
        aria-valuenow={queue.done}
        className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-ink/10"
      >
        <div
          className="h-full origin-left rounded-full bg-brand transition-transform duration-300"
          style={{ transform: `scaleX(${percent / 100})` }}
        />
      </div>
    </section>
  );
}

function titleOf(queue: QueueState): string {
  if (!queue.running) return `发布结束，处理了 ${queue.done} / ${queue.total} 款`;
  return `正在提交 ${queue.current}（${queue.done} / ${queue.total}）`;
}

function summaryOf(queue: QueueState): string {
  const parts = [
    [queue.accepted, "已受理"],
    [queue.rejected, "被拒绝"],
    [queue.unknown, "待核对"],
    [queue.unsent, "没有发出"],
    [queue.skipped, "已跳过"],
  ] as const;
  const text = parts.filter(([count]) => count > 0).map(([count, label]) => `${label} ${count}`);
  return text.length > 0 ? text.join("，") : "等待妙手返回";
}

import { XIcon } from "@phosphor-icons/react";
import { useEffect } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/Button";
import { usePublishStore } from "@/stores/publish";
import type { QueueState } from "@/types";

/** 独占窗口底部一行，切换页面仍可查看进度，列表末行始终能滚进视口。 */
export function QueueBar() {
  const { queue, queueError, stop, watch, dismiss } = usePublishStore();

  useEffect(() => {
    // 界面刷新后，如果后端还在发布，接着显示进度
    void watch();
  }, [watch]);

  if (!queue && !queueError) return null;
  const summary = queueError || (queue && (queue.note || summaryOf(queue)));

  return (
    <section
      aria-label="发布进度"
      aria-live="polite"
      className="shrink-0 border-t border-line bg-white px-5 py-2.5"
    >
      <div className="flex items-center gap-3">
        {queueError ? (
          <p className="shrink-0 font-semibold text-attention">进度暂未更新，正在重试</p>
        ) : (
          queue && (
            <p className="max-w-[40%] truncate font-semibold text-ink" title={titleOf(queue)}>
              {titleOf(queue)}
            </p>
          )
        )}
        <p className="min-w-0 flex-1 truncate text-muted" title={summary || undefined}>
          {summary}
        </p>
        {queueError && <Button onClick={() => void watch()}>刷新进度</Button>}
        {queue?.batchId && !queueError && (
          <Link
            to={`/records?batch=${queue.batchId}`}
            className="shrink-0 rounded px-2 py-1 font-medium text-accent hover:bg-accent-soft"
          >
            查看批次 #{queue.batchId}
          </Link>
        )}
        {queue?.running ? (
          <Button disabled={queue.stopping} onClick={() => void stop()}>
            {queue.stopping ? "等待当前这款" : "停止队列"}
          </Button>
        ) : (
          !queueError && (
            <Button variant="ghost" square aria-label="关闭进度" onClick={dismiss}>
              <XIcon size={15} />
            </Button>
          )
        )}
      </div>
      {queue?.running && !queueError && (
        <div
          role="progressbar"
          aria-label="已处理商品"
          aria-valuemin={0}
          aria-valuemax={queue.total}
          aria-valuenow={queue.done}
          className="mt-2 h-1 overflow-hidden rounded-full bg-canvas"
        >
          <div
            className="h-full origin-left rounded-full bg-accent transition-transform duration-300"
            style={{ transform: `scaleX(${queue.total ? queue.done / queue.total : 0})` }}
          />
        </div>
      )}
    </section>
  );
}

function titleOf(queue: QueueState): string {
  if (!queue.running) return `发布结束，处理了 ${queue.done} / ${queue.total} 款`;
  const action = queue.stopping ? "正在停止" : queue.current ? "正在提交" : "准备提交";
  const current = queue.current ? ` · ${queue.current}` : "";
  return `${action} ${queue.done} / ${queue.total} 款${current}`;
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

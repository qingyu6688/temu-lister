import { ClockCounterClockwiseIcon } from "@phosphor-icons/react";
import { useMemo, useState, type ReactNode } from "react";

import { BatchResults } from "@/components/ui/BatchResults";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import type { PublishBatchDetail, PublishBatchItem } from "@/types/publishBatch";
import { cn } from "@/utils/cn";
import { BATCH_STATES, OUTCOMES } from "@/utils/publishBatch";

interface BatchRowsProps {
  batch: PublishBatchDetail;
  onLocate: (id: number) => void;
  children: ReactNode;
}

function RunHistory({ batch }: { batch: PublishBatchDetail }) {
  const [open, setOpen] = useState(false);
  const close = (): void => setOpen(false);
  return (
    <>
      <Button className="px-2.5" onClick={() => setOpen(true)}>
        <ClockCounterClockwiseIcon size={15} />
        轮次记录 · {batch.rounds}
      </Button>
      <Dialog
        open={open}
        title={`批次 #${batch.id} · 轮次记录`}
        description="每轮只核对当时未开始的商品。整批汇总按款式计算，不重复累加各轮计划数。"
        className="w-[720px]"
        onClose={close}
        footer={<Button onClick={close}>关闭</Button>}
      >
        <ol data-selectable className="divide-y divide-line">
          {batch.runs.map((run) => (
            <li key={run.id} className="py-3">
              <div className="flex items-center justify-between gap-4">
                <span className="font-semibold text-ink">
                  第 {run.number} 轮 · {run.number === 1 ? "首次发布" : "续跑"}
                </span>
                <span className="mr-auto">{BATCH_STATES[run.state]}</span>
                <span>
                  计划 {run.total} 款，已开始 {run.started} 款
                </span>
              </div>
              <p className="mt-1 text-xs text-muted">
                开始于 {run.createdAt.replace("T", " ")}
                {run.finishedAt && `  ·  结束于 ${run.finishedAt.replace("T", " ")}`}
              </p>
              {run.note && <p className="mt-2 break-all text-attention">{run.note}</p>}
            </li>
          ))}
        </ol>
      </Dialog>
    </>
  );
}

function ItemRow({ item, onLocate }: { item: PublishBatchItem; onLocate: (id: number) => void }) {
  const { outcome, productId } = item;
  const pending = outcome === "pending";
  const note = item.reason || item.message || (pending && item.resumable ? "可重新核对" : "");
  return (
    <tr className="border-b border-line align-top hover:bg-sunken [&_td]:py-2.5 [&_td]:pr-3">
      <td className="pl-3">
        <p className="truncate font-medium text-ink" title={item.title}>
          {item.title || item.folderName}
        </p>
        <p
          className="mt-0.5 truncate text-xs text-muted"
          title={`${item.folderName} · ${item.sku}`}
        >
          {item.folderName} · {item.sku || "没有货号"}
        </p>
      </td>
      <td>{item.round ? `第 ${item.round} 轮` : "—"}</td>
      <td>
        <span
          className={cn(
            "inline-block rounded px-1.5 py-0.5 text-xs font-medium",
            outcome === "accepted"
              ? "bg-success-soft text-success"
              : pending
                ? "bg-canvas text-body"
                : outcome === "submitting"
                  ? "bg-accent-soft text-accent"
                  : "bg-attention-soft text-attention",
          )}
        >
          {OUTCOMES[outcome]}
        </span>
      </td>
      <td className="break-all">{item.collectBoxId || "—"}</td>
      <td className="break-all">
        {note && <p className={cn(!item.resumable && pending && "text-attention")}>{note}</p>}
        {item.reason && item.message && item.reason !== item.message && <p>{item.message}</p>}
        <time className="text-xs text-muted" dateTime={item.updatedAt}>
          {item.updatedAt.replace("T", " ")}
        </time>
      </td>
      <td className="text-right">
        {productId === null ? (
          <span className="text-xs text-muted">本机已删除</span>
        ) : (
          <Button
            className="h-7 px-2 text-accent"
            variant="ghost"
            onClick={() => onLocate(productId)}
          >
            查看商品
          </Button>
        )}
      </td>
    </tr>
  );
}

export function PublishBatchRows({ batch, onLocate, children }: BatchRowsProps) {
  const { items, pending, resumable } = batch;
  const rows = useMemo(
    () => ({
      all: items,
      problems: items.filter((item) => item.outcome === "pending"),
    }),
    [items],
  );
  const counts = new Map<PublishBatchItem["outcome"], number>();
  for (const { outcome } of items) counts.set(outcome, (counts.get(outcome) ?? 0) + 1);
  const excluded = pending - resumable;

  return (
    <>
      <div className="mt-3 mb-1 flex items-center justify-between gap-4 rounded-lg bg-sunken px-3.5 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <h2 className="font-semibold text-ink">整批汇总 · {batch.total} 款</h2>
            {Array.from(counts, ([status, total]) => (
              <span
                key={status}
                className={cn(
                  status === "accepted"
                    ? "text-success"
                    : status === "submitting" || status === "pending"
                      ? "text-body"
                      : "text-attention",
                )}
              >
                {OUTCOMES[status]} {total}
              </span>
            ))}
          </div>
          <p className="mt-1 text-xs text-muted">
            {excluded > 0 && batch.state !== "running"
              ? `未开始款中有 ${excluded} 款无法续跑，原因见下方明细。`
              : "已受理的商品请在「发布任务」中核对最终结果。"}
            {pending > 0 && batch.state !== "running" && resumable > 0 && "续跑前需再次确认。"}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          <RunHistory batch={batch} />
          {children}
        </div>
      </div>
      <BatchResults batch={rows} problemLabel="只看未开始">
        {(visible) => (
          <table data-selectable className="w-full table-fixed text-left">
            <thead className="border-b border-line text-xs text-muted [&_th]:py-2 [&_th]:font-medium">
              <tr>
                <th className="w-[29%] pl-3">商品 / 文件夹 · 货号</th>
                <th className="w-20">开始轮次</th>
                <th className="w-22">提交结果</th>
                <th className="w-[16%]">采集箱 ID</th>
                <th>说明 / 更新时间</th>
                <th className="w-24 pr-3 text-right">本机商品</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((item, index) => (
                <ItemRow
                  key={item.productId ?? `deleted-${index}`}
                  item={item}
                  onLocate={onLocate}
                />
              ))}
            </tbody>
          </table>
        )}
      </BatchResults>
    </>
  );
}

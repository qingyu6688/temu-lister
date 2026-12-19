import { CircleNotchIcon } from "@phosphor-icons/react";
import { useMemo, useRef, useState } from "react";

import { Thumb } from "@/components/Thumb";
import { BatchResults } from "@/components/ui/BatchResults";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { usePublishStore } from "@/stores/publish";
import type { PublishPlan, PublishPlanItem, PublishRoute } from "@/types";
import { publishBatch } from "@/utils/batchPages";
import { messageOf } from "@/utils/errors";

const ROUTE_LABELS: Record<PublishRoute, string> = {
  direct: "新款直发",
  collect_box: "用原采集箱",
};

interface PublishDialogProps {
  plan: PublishPlan;
  onClose: () => void;
  onLocate: (id: number) => void;
  onCheck: () => boolean;
}

export function PublishDialog({ plan, onClose, onLocate, onCheck }: PublishDialogProps) {
  const start = usePublishStore((state) => state.start);
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const [error, setError] = useState("");
  const { template, items } = plan;
  const batch = useMemo(() => publishBatch(items), [items]);
  const { readyIds, usesSavedContent } = batch;
  const close = (): void => {
    if (!submitting.current) onClose();
  };

  const submit = async (): Promise<void> => {
    if (submitting.current || !readyIds.length || !onCheck()) return;
    if (!plan.planToken) {
      setError("确认信息不完整，请返回后重新核对发布");
      return;
    }
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      await start(readyIds, template.shopId, template.site, plan.planToken, plan.resumeBatchId);
      onClose();
    } catch (reason) {
      submitting.current = false;
      setError(messageOf(reason));
      setBusy(false);
    }
  };

  const summary = (
    <div className="max-h-[28vh] overflow-y-auto">
      {error && (
        <p role="alert" className="mb-2 break-words text-danger">
          {error}
        </p>
      )}
      <dl className="grid grid-cols-3 gap-3 rounded-lg bg-canvas px-4 py-3">
        <Fact label="目标店铺" value={template.shopName} />
        <Fact label="站点" value={template.siteName} />
        <Fact label="提交方式" value={usesSavedContent ? "含原采集箱内容" : "新款直发"} />
        <Fact label="店铺模板" value={template.shopTemplate || "未使用"} />
        <Fact label="产品模板" value={template.productTemplate || "未使用"} />
        <Fact label="SKU 模板" value={template.skuTemplate || "未使用"} />
      </dl>
      {usesSavedContent && (
        <p className="mt-2 text-attention">
          「用原采集箱」的商品发布的是妙手里已保存的内容，在这里改过的标题和图片不会带过去。
        </p>
      )}
    </div>
  );

  return (
    <Dialog
      open
      onClose={close}
      title={
        busy
          ? "正在提交发布任务"
          : plan.resumeBatchId
            ? `确认续跑 · 发布批次 #${plan.resumeBatchId}`
            : "确认发布"
      }
      description={`${plan.resumeBatchId ? "本次核对未开始款" : "共选"} ${items.length} 款，跳过 ${batch.problems.length} 款，实际提交 ${readyIds.length} 款。筛选和翻页不改变提交范围。`}
      className="w-[900px]"
      footer={
        busy ? null : (
          <>
            <span className="mr-auto self-center text-attention">
              确认后将向妙手提交真实发布任务。
            </span>
            <Button variant="ghost" onClick={close}>
              返回修改
            </Button>
            <Button variant="primary" disabled={!readyIds.length} onClick={() => void submit()}>
              发布 {readyIds.length} 款到
              <span className="max-w-56 truncate" title={template.shopName}>
                {template.shopName}
              </span>
            </Button>
          </>
        )
      }
    >
      {busy ? (
        <>
          {summary}
          <div role="status" className="mt-5 flex items-center gap-3 pb-3">
            <CircleNotchIcon size={22} className="shrink-0 animate-spin text-accent" />
            <p>
              正在重新核对全部商品资料，通过后将自动向妙手提交 {readyIds.length} 款。
              请勿重复点击或关闭程序。
            </p>
          </div>
        </>
      ) : (
        <BatchResults batch={batch} problemLabel="只看跳过" summary={summary}>
          {(rows) => (
            <table className="w-full table-fixed text-left">
              <thead className="border-b border-line text-xs text-muted">
                <tr>
                  <th className="w-15 py-2 font-normal">首图</th>
                  <th className="font-normal">标题</th>
                  <th className="w-28 font-normal">货号</th>
                  <th className="w-12 font-normal">图片</th>
                  <th className="w-24 font-normal">方式</th>
                  <th className="w-48 font-normal">状态</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <PlanRow key={item.id} item={item} onLocate={onLocate} />
                ))}
              </tbody>
            </table>
          )}
        </BatchResults>
      )}
    </Dialog>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="break-all text-sm font-semibold text-ink" title={value}>
        {value}
      </dd>
    </div>
  );
}

function PlanRow({ item, onLocate }: { item: PublishPlanItem; onLocate: (id: number) => void }) {
  return (
    <tr className="border-b border-line align-top">
      <td className="py-2.5">
        <Thumb kind="product" id={item.coverImageId} alt="" className="size-11 rounded-lg" />
      </td>
      <td className="py-2.5 pr-4">
        <p data-selectable className="line-clamp-2 break-words text-ink" title={item.title}>
          {item.title || "还没有标题"}
        </p>
        <p className="truncate text-xs text-muted">{item.folderName}</p>
      </td>
      <td data-selectable className="truncate py-2.5 pr-3" title={item.sku}>
        {item.sku}
      </td>
      <td className="py-2.5">{item.imageCount}</td>
      <td className="py-2.5">
        {ROUTE_LABELS[item.route]}
        {item.route === "collect_box" && (
          <p className="break-all text-xs text-attention">
            沿用妙手内容
            <br />
            {item.collectBoxId}
          </p>
        )}
      </td>
      <td className="break-words py-2.5">
        {item.blockers.length === 0 ? (
          <span className="font-medium text-success">可以发布</span>
        ) : (
          <>
            <p className="font-medium text-attention">本次跳过</p>
            {item.blockers.map((blocker) => (
              <p key={blocker} className="text-attention">
                {blocker}
              </p>
            ))}
            <button
              type="button"
              onClick={() => onLocate(item.id)}
              className="mt-0.5 rounded text-ink underline underline-offset-3 hover:text-accent"
            >
              查看商品
            </button>
          </>
        )}
      </td>
    </tr>
  );
}

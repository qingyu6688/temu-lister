import { useState } from "react";

import { Thumb } from "@/components/Thumb";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { usePublishStore } from "@/stores/publish";
import type { PublishPlan, PublishPlanItem, PublishRoute } from "@/types";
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
  const [error, setError] = useState("");
  const { template, items } = plan;
  const ready = items.filter((item) => item.blockers.length === 0);
  const blocked = items.filter((item) => item.blockers.length > 0);
  const usesSavedContent = ready.some((item) => item.route === "collect_box");

  const submit = async (): Promise<void> => {
    if (!onCheck()) return;
    setBusy(true);
    setError("");
    try {
      await start(
        ready.map((item) => item.id),
        template.shopId,
        template.site,
      );
      onClose();
    } catch (reason) {
      setError(messageOf(reason));
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={() => !busy && onClose()}
      title="确认发布"
      description="点发布后会向妙手提交真实任务，请核对店铺、站点和商品。"
      className="w-[860px]"
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            返回修改
          </Button>
          <Button
            variant="primary"
            disabled={busy || ready.length === 0}
            onClick={() => void submit()}
          >
            {busy ? "正在提交" : `发布 ${ready.length} 款到 ${template.shopName}`}
          </Button>
        </>
      }
    >
      <dl className="mb-4 grid grid-cols-3 gap-4 rounded-2xl bg-canvas px-4 py-3">
        <Fact label="目标店铺" value={template.shopName} />
        <Fact label="站点" value={template.siteName} />
        <Fact label="模板" value={template.shopTemplate || template.productTemplate} />
      </dl>
      {error && (
        <p role="alert" className="mb-3 text-danger">
          {error}
        </p>
      )}
      {usesSavedContent && (
        <p className="mb-3 text-muted">
          「用原采集箱」的商品发布的是妙手里已保存的内容，在这里改过的标题和图片不会带过去。
        </p>
      )}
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
          {[...blocked, ...ready].map((item) => (
            <PlanRow key={item.id} item={item} onLocate={onLocate} />
          ))}
        </tbody>
      </table>
    </Dialog>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="truncate text-[15px] font-semibold text-ink" title={value}>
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
        <p data-selectable className="line-clamp-2 text-ink">
          {item.title || "还没有标题"}
        </p>
        <p className="truncate text-xs text-muted">{item.folderName}</p>
      </td>
      <td data-selectable className="truncate py-2.5 pr-3">
        {item.sku}
      </td>
      <td className="py-2.5">{item.imageCount}</td>
      <td className="py-2.5">{ROUTE_LABELS[item.route]}</td>
      <td className="py-2.5">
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

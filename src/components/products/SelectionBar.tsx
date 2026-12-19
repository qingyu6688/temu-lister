import { useState } from "react";

import { validateProducts } from "@/api/products";
import { getPublishPlan } from "@/api/publish";
import { PublishDialog } from "@/components/publish/PublishDialog";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import {
  getBatchIssue,
  selectBatchItems,
  useProductStore,
  type BatchItem,
} from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { PreviewItem, PublishPlan } from "@/types";

import { CoverDialog } from "./CoverDialog";
import { PreviewDialog } from "./PreviewDialog";

type OpenDialog =
  | { kind: "delete" }
  | { kind: "cover" }
  | { kind: "preview"; report: PreviewItem[] }
  | { kind: "publish"; plan: PublishPlan };

export function SelectionBar() {
  const { items, checked, clearChecked, remove, open } = useProductStore();
  const [dialog, setDialog] = useState<OpenDialog | null>(null);
  // 进度栏和批量栏在同一位置，发布时先让位给进度
  const queueVisible = usePublishStore((state) => state.queue !== null);
  const [busy, setBusy] = useState(false);
  const selected = selectBatchItems(items, checked);
  const ids = selected.map((item) => item.id);
  const close = () => setDialog(null);

  const locate = (id: number): void => {
    close();
    void open(id);
  };

  const checkBatch = (batch: readonly BatchItem[]): boolean => {
    const issue = getBatchIssue(batch);
    if (!issue) return true;
    if (issue.id !== undefined) locate(issue.id);
    else close();
    showError(issue.message);
    return false;
  };

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      showError(error);
    } finally {
      setBusy(false);
    }
  };

  const review = (kind: "preview" | "publish"): Promise<void> =>
    run(async () => {
      if (!checkBatch(selected)) return;
      const result: OpenDialog =
        kind === "preview"
          ? { kind, report: await validateProducts(ids) }
          : { kind, plan: await getPublishPlan(ids) };
      if (checkBatch(selected)) setDialog(result);
    });

  const confirmDelete = () =>
    run(async () => {
      const deleted = await remove(ids);
      close();
      showInfo(`已删除 ${deleted} 款商品记录`);
    });

  const blocked = busy || ids.length === 0;

  return (
    <>
      {checked.size > 0 && !queueVisible && (
        <div className="glass-strong absolute inset-x-3 bottom-3 z-bar flex h-13 animate-pop items-center gap-2 rounded-full pr-2.5 pl-5">
          <span className="font-semibold text-accent">已勾选 {checked.size} 款</span>
          {ids.length !== checked.size && (
            <span className="text-attention" title="批量操作只处理当前筛选结果里勾选的商品">
              筛选内 {ids.length} 款
            </span>
          )}
          <Button variant="ghost" onClick={clearChecked}>
            清空勾选
          </Button>
          <span className="ml-auto" />
          <Button variant="ghost" disabled={blocked} onClick={() => setDialog({ kind: "delete" })}>
            删除
          </Button>
          <Button variant="ghost" disabled={blocked} onClick={() => setDialog({ kind: "cover" })}>
            批量设置首图
          </Button>
          <Button disabled={blocked} onClick={() => void review("preview")}>
            校验并预览
          </Button>
          <Button variant="primary" disabled={blocked} onClick={() => void review("publish")}>
            发布产品
          </Button>
        </div>
      )}
      {dialog?.kind === "preview" && (
        <PreviewDialog
          report={dialog.report}
          onClose={close}
          onLocate={locate}
          onCheck={() => checkBatch(dialog.report)}
        />
      )}
      {dialog?.kind === "publish" && (
        <PublishDialog
          plan={dialog.plan}
          onClose={close}
          onLocate={locate}
          onCheck={() => checkBatch(dialog.plan.items)}
        />
      )}
      {dialog?.kind === "cover" && <CoverDialog ids={ids} onClose={close} />}
      <Dialog
        open={dialog?.kind === "delete"}
        onClose={close}
        title={`删除 ${ids.length} 款商品？`}
        description="只删除软件里的记录，包括标题、货号和图片顺序。电脑上的原文件、妙手里的商品和发布历史不受影响。"
        footer={
          <>
            <Button variant="ghost" onClick={close}>
              取消
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => void confirmDelete()}>
              删除记录
            </Button>
          </>
        }
      />
    </>
  );
}

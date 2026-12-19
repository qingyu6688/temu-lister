import { CaretDownIcon, SparkleIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { clearThumbCache } from "@/api/images";
import { planTitles } from "@/api/titleJobs";
import { PublishDialog } from "@/components/publish/PublishDialog";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Menu, MenuItem } from "@/components/ui/Menu";
import { useBatchCheck } from "@/hooks/useBatchCheck";
import {
  getBatchIssue,
  getSelectionIssue,
  selectBatchItems,
  useProductStore,
  type BatchItem,
} from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { PreviewItem, ProductSummary, PublishPlan } from "@/types";
import type { TitlePlan } from "@/types/titleJobs";
import { titleRequestIds } from "@/utils/titleJobs";

import { BatchProgress } from "./BatchProgress";
import { CoverDialog } from "./CoverDialog";
import { MaterialScanDialog } from "./MaterialScanDialog";
import { PreviewDialog } from "./PreviewDialog";
import { TitleDialog } from "./TitleDialog";

type OpenDialog =
  | { kind: "delete" | "cover"; ids: number[] }
  | { kind: "materials"; batch: ProductSummary[] }
  | { kind: "titles"; plan: TitlePlan; batch: BatchItem[]; ids: number[] }
  | { kind: "preview"; report: PreviewItem[] }
  | { kind: "publish"; plan: PublishPlan };

export function SelectionBar() {
  const {
    items,
    checked,
    clearChecked,
    remove,
    open,
    loading,
    loadError,
    savingIds,
    reorderingIds,
  } = useProductStore();
  const [dialog, setDialog] = useState<OpenDialog | null>(null);
  const { queue, syncing, queueError } = usePublishStore();
  const [busy, setBusy] = useState(false);
  const { run: check, progress, cancel } = useBatchCheck();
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
      let result: OpenDialog;
      if (kind === "preview") {
        const report = await check("preview", ids);
        if (!report) return;
        result = { kind, report };
      } else {
        const plan = await check("plan", ids);
        if (!plan) return;
        result = { kind, plan };
      }
      if (!checkBatch(selected)) return;
      // 文件可能在导入后被替换，结果弹窗要读取本次校验后的首图。
      clearThumbCache();
      setDialog(result);
    });

  const beginEdit = (kind: "cover" | "delete"): void => {
    const issue = getSelectionIssue(ids);
    if (issue) return showError(issue);
    setDialog({ kind, ids });
  };

  const prepareTitles = async (): Promise<void> => {
    if (!checkBatch(selected)) return;
    const plan = await planTitles(ids);
    if (!checkBatch(selected)) return;
    const requestIds = titleRequestIds(plan, selected);
    clearThumbCache();
    setDialog({ kind: "titles", plan, ids: requestIds, batch: selected });
  };

  const confirmDelete = (snapshot: number[]) =>
    run(async () => {
      const issue = getSelectionIssue(snapshot);
      if (issue) {
        close();
        showError(issue);
        return;
      }
      const deleted = await remove(snapshot);
      close();
      showInfo(`已删除 ${deleted} 款商品记录`);
    });

  const changing = ids.some((id) => savingIds.includes(id) || reorderingIds.includes(id));
  const blocked =
    busy || !!progress || syncing || loading || !!loadError || ids.length === 0 || changing;
  const deleteIds = dialog?.kind === "delete" ? dialog.ids : [];
  const outside = checked.size - ids.length;

  return (
    <>
      {checked.size > 0 && !queue?.running && (
        <div className="flex min-h-15 shrink-0 flex-wrap items-center gap-2 border-t border-line bg-white px-4 py-2">
          <div className="mr-auto leading-5" aria-live="polite">
            <p className="font-semibold text-accent">
              {loading ? "读取商品中" : loadError ? "等待刷新" : `本次操作 ${ids.length} 款`}
            </p>
            {!loading && !loadError && outside > 0 && (
              <p className="text-xs text-attention">筛选外 {outside} 款不处理</p>
            )}
          </div>
          <Menu
            align="end"
            trigger={
              <Button variant="ghost">
                更多 <CaretDownIcon size={12} />
              </Button>
            }
          >
            <MenuItem onSelect={clearChecked}>清空全部勾选</MenuItem>
            <MenuItem disabled={blocked} onSelect={() => beginEdit("cover")}>
              批量设置首图
            </MenuItem>
            <MenuItem
              disabled={blocked || !!queueError}
              onSelect={() => {
                if (checkBatch(selected)) setDialog({ kind: "materials", batch: selected });
              }}
            >
              批量核对素材
            </MenuItem>
            <MenuItem disabled={blocked} onSelect={() => beginEdit("delete")}>
              <span className="text-danger">删除选中商品</span>
            </MenuItem>
          </Menu>
          <Button disabled={blocked || !!queueError} onClick={() => void run(prepareTitles)}>
            <SparkleIcon size={15} className="text-accent" />
            AI 补标题
          </Button>
          <Button disabled={blocked} onClick={() => void review("preview")}>
            校验并预览
          </Button>
          <Button
            variant="primary"
            disabled={blocked || syncing || !!queueError}
            onClick={() => void review("publish")}
          >
            {changing ? "正在保存" : "核对发布"}
          </Button>
        </div>
      )}
      {progress && (
        <Dialog
          open
          onClose={cancel}
          title={progress.kind === "plan" ? "发布前核对" : "校验并预览"}
          footer={null}
        >
          <BatchProgress progress={progress} onCancel={cancel} />
        </Dialog>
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
      {dialog?.kind === "cover" && <CoverDialog ids={dialog.ids} onClose={close} />}
      {dialog?.kind === "materials" && <MaterialScanDialog batch={dialog.batch} onClose={close} />}
      {dialog?.kind === "titles" && (
        <TitleDialog plan={dialog.plan} batch={dialog.batch} ids={dialog.ids} onClose={close} />
      )}
      <Dialog
        open={dialog?.kind === "delete"}
        onClose={() => !busy && close()}
        title={`删除 ${deleteIds.length} 款商品？`}
        description="只删除软件里的记录，包括标题、货号和图片顺序。电脑上的原文件、妙手里的商品和发布历史不受影响。"
        footer={
          <>
            <Button variant="ghost" disabled={busy} onClick={close}>
              取消
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => void confirmDelete(deleteIds)}>
              删除记录
            </Button>
          </>
        }
      />
    </>
  );
}

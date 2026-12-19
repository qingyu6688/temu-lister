import { useRef, useState } from "react";

import { applyTitles } from "@/api/titleJobs";
import { Thumb } from "@/components/Thumb";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Dialog } from "@/components/ui/Dialog";
import { TextArea } from "@/components/ui/Field";
import { useProductStore } from "@/stores/products";
import type { TitleJob, TitlePlan } from "@/types/titleJobs";
import { cn } from "@/utils/cn";
import { messageOf } from "@/utils/errors";
import { checkTitleReceipt, titleEdits, titleError, titleText } from "@/utils/titleJobs";

interface ReviewProps {
  job: TitleJob;
  plan: TitlePlan;
  onCheck: (saved: number[]) => string;
  onClose: () => void;
}

export function TitleReview({ job, plan, onCheck, onClose }: ReviewProps) {
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [checked, setChecked] = useState(new Set<number>());
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<number[]>([]);
  const [skipped, setSkipped] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [discard, setDiscard] = useState(false);
  const writing = useRef(false);

  const suggestions = job.items.filter(({ title, error }) => title && !error);
  const available = suggestions.filter(({ id }) => !saved.includes(id) && !(id in skipped));
  const selected = titleEdits(job, checked, drafts);
  const invalid = selected.filter((item) => titleError(item.title, plan.maxLength));
  const failed = job.done - suggestions.length;
  const rows = plan.items.filter((row) => !row.reason);
  const skippedCount = Object.keys(skipped).length;
  const unsaved = suggestions.length - saved.length;

  const toggle = (id: number): void => {
    const next = new Set(checked);
    if (!next.delete(id)) next.add(id);
    setChecked(next);
  };

  const close = (): void => {
    if (writing.current) return;
    if (unsaved) setDiscard(true);
    else onClose();
  };

  const save = async (): Promise<void> => {
    if (writing.current || invalid.length || !selected.length) return;
    const reason = onCheck(saved);
    if (reason) return setError(reason);
    writing.current = true;
    setBusy(true);
    setError("");
    try {
      const receipt = await applyTitles(job.jobId, selected);
      checkTitleReceipt(receipt, selected);
      setSaved([...saved, ...receipt.saved]);
      setSkipped({
        ...skipped,
        ...Object.fromEntries(receipt.skipped.map((row) => [row.id, row.reason])),
      });
      setChecked(new Set());
    } catch (cause) {
      setError(messageOf(cause) + " 请先核对写入结果，不会自动重试。");
    } finally {
      await useProductStore.getState().reload();
      writing.current = false;
      setBusy(false);
    }
  };

  const status =
    job.state === "cancelled" ? "已停止" : job.state === "failed" ? "生成中断" : "生成结束";
  return (
    <>
      <Dialog
        open
        title="审核英文标题"
        description={`${status} · 获得 ${suggestions.length} 款建议，${failed} 款失败，${job.total - job.done} 款未处理。仅勾选的标题会写入本机商品库及各款的 title.txt。`}
        className="w-[850px]"
        onClose={close}
        footer={
          <>
            <p role="status" className="mr-auto self-center">
              {saved.length || skippedCount
                ? `已写入 ${saved.length} 款，跳过 ${skippedCount} 款`
                : "不会覆盖已有文件，也不会发布商品。"}
              {invalid.length > 0 && (
                <span className="ml-3 text-danger">{invalid.length} 款标题需修正</span>
              )}
            </p>
            <Button variant="ghost" disabled={busy} onClick={close}>
              {unsaved ? "关闭" : "完成"}
            </Button>
            {available.length > 0 && (
              <Button
                variant="primary"
                disabled={busy || !selected.length || invalid.length > 0}
                onClick={() => void save()}
              >
                {busy ? "正在写入" : `写入 ${selected.length} 款`}
              </Button>
            )}
          </>
        }
      >
        <div className="sticky top-0 z-10 bg-white">
          {job.error && <p className="mb-2 break-words text-attention">{job.error}</p>}
          {error && (
            <p role="alert" className="mb-2 break-words text-danger">
              {error}
            </p>
          )}
          {available.length > 0 && (
            <div className="flex items-center gap-3 rounded-md bg-sunken px-3 py-2.5">
              <Checkbox
                checked={
                  checked.size === 0
                    ? false
                    : checked.size === available.length
                      ? true
                      : "indeterminate"
                }
                label="全选可写入标题"
                onChange={() =>
                  !busy &&
                  setChecked(
                    new Set(
                      checked.size === available.length ? [] : available.map((item) => item.id),
                    ),
                  )
                }
              />
              <span className="font-medium text-ink">全选可写入标题 · {available.length}</span>
              <span className="ml-auto text-xs text-muted">
                请核对商品特征、材质和规格，可直接修改建议。
              </span>
            </div>
          )}
        </div>
        <ul className="divide-y divide-line">
          {rows.map((row, index) => {
            const { id, folderName } = row;
            const result = job.items[index];
            const value = drafts[id] ?? result?.title ?? "";
            const issue = titleError(value, plan.maxLength);
            const editable =
              !!result?.title && !result.error && !saved.includes(id) && !(id in skipped);
            return (
              <li
                key={id}
                className="grid grid-cols-[16px_48px_132px_minmax(0,1fr)] items-center gap-3 px-3 py-3"
              >
                <span>
                  {editable && (
                    <Checkbox
                      checked={checked.has(id)}
                      onChange={() => !busy && toggle(id)}
                      label={"写入 " + folderName}
                    />
                  )}
                </span>
                <Thumb
                  kind="product"
                  id={row.coverImageId}
                  alt=""
                  className="size-12 rounded-md [&_img]:object-contain"
                />
                <p className="break-all text-ink">{folderName}</p>
                {editable ? (
                  <div>
                    <TextArea
                      aria-label={folderName + " 的英文标题"}
                      disabled={busy}
                      rows={2}
                      className={cn("block", issue && "border-danger")}
                      value={value}
                      aria-invalid={!!issue}
                      onChange={(event) => setDrafts({ ...drafts, [id]: event.target.value })}
                    />
                    <div
                      className={cn(
                        "mt-1 flex justify-between text-xs",
                        issue ? "text-danger" : "text-muted",
                      )}
                    >
                      <span>{issue}</span>
                      <span>
                        {Array.from(titleText(value)).length} / {plan.maxLength}
                      </span>
                    </div>
                  </div>
                ) : (
                  <div data-selectable className="break-words">
                    {value && <p className="mb-1">{titleText(value)}</p>}
                    {saved.includes(id) ? (
                      <span className="text-success">已写入</span>
                    ) : (
                      <span className="text-attention">
                        {skipped[id] ? "跳过 · " + skipped[id] : result?.error || "未处理"}
                      </span>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </Dialog>
      {discard && (
        <Dialog
          open
          title="放弃未写入的建议？"
          description={`还有 ${unsaved} 款建议尚未写入。关闭后这些建议将丢失，重新生成可能再次收费。`}
          onClose={() => setDiscard(false)}
          footer={
            <>
              <Button onClick={() => setDiscard(false)}>继续审核</Button>
              <Button variant="danger" onClick={onClose}>
                放弃并关闭
              </Button>
            </>
          }
        />
      )}
    </>
  );
}

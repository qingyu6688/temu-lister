import type { BatchItem } from "@/stores/products";
import type { TitleEdit, TitleJob, TitlePlan, TitleReceipt } from "@/types/titleJobs";

import { TITLE_MAX_LENGTH } from "./constants";
import { MAX_BATCH } from "./titleSettings";

/** 先核对原勾选和本地计划，再提取被允许发送的商品。 */
export function titleRequestIds(plan: TitlePlan, batch: readonly BatchItem[]): number[] {
  const ids = plan.items.filter((row) => !row.reason).map((row) => row.id);
  if (
    !plan.planId ||
    plan.items.length !== batch.length ||
    new Set(ids).size !== ids.length ||
    !Number.isInteger(plan.batchLimit) ||
    plan.batchLimit < 1 ||
    plan.batchLimit > MAX_BATCH ||
    ids.length > plan.batchLimit ||
    !Number.isInteger(plan.maxLength) ||
    plan.maxLength < 1 ||
    plan.maxLength > TITLE_MAX_LENGTH ||
    (plan.ready && (!plan.baseUrl || !plan.model)) ||
    plan.items.some((row, index) => {
      const source = batch[index];
      if (row.id !== source.id) return true;
      return (
        !row.reason &&
        (source.title.trim() !== "" ||
          !row.coverImageId ||
          row.coverImageId !== source.coverImageId)
      );
    })
  ) {
    throw new Error("标题计划与当前商品或服务配置不符，请刷新后重新核对。");
  }
  return plan.ready ? ids : [];
}

export function checkTitleProgress(job: TitleJob, ids: number[], previous?: TitleJob): void {
  if (
    !job.jobId ||
    !["running", "cancelling", "completed", "cancelled", "failed"].includes(job.state) ||
    (previous && (job.jobId !== previous.jobId || job.done < previous.done)) ||
    job.total !== ids.length ||
    job.done !== job.items.length ||
    job.done > job.total ||
    (job.state === "completed" && job.done !== job.total) ||
    job.items.some((item, i) => item.id !== ids[i])
  ) {
    throw new Error("返回的标题与本次发送范围不符，请核对任务状态。");
  }
}

export function titleText(value: string): string {
  return value.trim().replace(/\s+/gu, " ");
}

export function titleError(value: string, limit: number): string {
  const title = titleText(value);
  if (!title) return "请填写英文标题";
  if (/[\p{Cc}\p{Cf}\p{Cs}]/u.test(title)) return "请移除不可见控制字符";
  if (!/[a-z]/i.test(title) || /\p{Script=Han}/u.test(title)) return "请使用英文标题";
  const extra = Array.from(title).length - limit;
  return extra > 0 ? "超出 " + extra + " 个字符" : "";
}

export function titleEdits(
  job: TitleJob,
  checked: ReadonlySet<number>,
  drafts: Readonly<Record<number, string>>,
): TitleEdit[] {
  return job.items
    .filter((item) => !item.error && item.title && checked.has(item.id))
    .map(({ id, title }) => ({ id, title: titleText(drafts[id] ?? title) }));
}

export function checkTitleReceipt(receipt: TitleReceipt, submitted: TitleEdit[]): void {
  const ids = [...receipt.saved, ...receipt.skipped.map((s) => s.id)];
  const requested = new Set(submitted.map((s) => s.id));
  if (
    new Set(ids).size !== submitted.length ||
    ids.length !== submitted.length ||
    ids.some((id) => !requested.has(id))
  ) {
    throw new Error("写入回执不完整，请检查本机标题和 title.txt。");
  }
}

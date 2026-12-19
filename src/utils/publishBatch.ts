import type { PublishPlan } from "@/types";
import type { PublishBatchDetail, PublishBatchItem, PublishBatchState } from "@/types/publishBatch";

export const BATCH_STATES: Record<PublishBatchState, string> = {
  running: "进行中",
  stopped: "已停止",
  interrupted: "已中断",
  completed: "已结束",
};

export const OUTCOMES: Record<PublishBatchItem["outcome"], string> = {
  pending: "未开始",
  submitting: "提交中",
  accepted: "已受理",
  rejected: "被拒绝",
  unknown: "待核对",
  unsent: "未发出",
  skipped: "已跳过",
};

/** 只按原批次顺序选取尚未发起过的款式。不能从当前页、商品勾选或失败状态推断续跑范围。 */
export function resumeIds(batch: PublishBatchDetail): number[] {
  const ids = batch.items.flatMap(({ outcome, productId, round, resumable }) =>
    outcome === "pending" && round === null && resumable && productId !== null && productId > 0
      ? [productId]
      : [],
  );
  if (
    batch.state === "running" ||
    ids.length !== batch.resumable ||
    batch.items.length !== batch.total ||
    new Set(ids).size !== ids.length
  ) {
    throw new Error("批次明细已变化，请先刷新本机记录。");
  }
  return ids;
}

interface ProductEdits {
  drafts: Readonly<Record<number, unknown>>;
  savingIds: readonly number[];
  reorderingIds: readonly number[];
}

/** 任务记录可跨商品筛选查看，草稿检查也必须涵盖当前筛选以外的未开始款。 */
export function checkResume(
  batch: PublishBatchDetail,
  edits: ProductEdits,
  plan?: PublishPlan,
): number[] {
  const ids = resumeIds(batch);
  if (!ids.length) throw new Error("本批没有可以继续核对的未开始款。");
  if (
    plan &&
    (!plan.planToken ||
      plan.resumeBatchId !== batch.id ||
      plan.template.shopId !== batch.shopId ||
      plan.template.site !== batch.site ||
      plan.items.length !== ids.length ||
      plan.items.some(({ id }, i) => id !== ids[i]))
  ) {
    throw new Error("本次核对与原批次的店铺、站点或商品范围不符，请重新核对。");
  }
  for (const id of ids) {
    if (edits.savingIds.includes(id) || edits.reorderingIds.includes(id)) {
      throw new Error("未开始款正在保存商品资料或图片顺序，请稍后再试。");
    }
    if (edits.drafts[id]) {
      const item = batch.items.find((row) => row.productId === id);
      throw new Error(
        `「${item?.folderName || id}」有未保存的修改，请点「查看商品」保存或还原后再核对。`,
      );
    }
  }
  return ids;
}

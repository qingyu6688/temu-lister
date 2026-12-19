import { describe, expect, it } from "vitest";

import type { PublishPlan, PublishPlanItem } from "@/types";
import type { PublishBatchDetail, PublishBatchItem } from "@/types/publishBatch";

import { publishBatch } from "./batchPages";
import { checkResume, resumeIds } from "./publishBatch";

function item(id: number | null, outcome: PublishBatchItem["outcome"]): PublishBatchItem {
  return {
    productId: id,
    title: "Sample",
    sku: `A-${id}`,
    folderName: `挂布${id}`,
    outcome,
    updatedAt: "",
    collectBoxId: "",
    message: "",
    reason: "",
    round: outcome === "pending" ? null : 1,
    resumable: outcome === "pending" && id !== null,
  };
}

const items = [
  item(2, "unknown"),
  item(5, "accepted"),
  item(9, "pending"),
  item(7, "unsent"),
  item(4, "skipped"),
  item(6, "rejected"),
  item(null, "pending"),
  item(3, "pending"),
  { ...item(11, "pending"), resumable: false, reason: "已另行提交" },
];
const batch: PublishBatchDetail = {
  id: 12,
  site: "US",
  siteName: "美国",
  shopId: "1",
  shopName: "店铺甲",
  total: items.length,
  pending: 4,
  resumable: 2,
  rounds: 1,
  createdAt: "",
  updatedAt: "",
  state: "stopped",
  items,
  runs: [],
};
const saved = { drafts: {}, savingIds: [], reorderingIds: [] };

function row(id: number, blockers: string[] = []): PublishPlanItem {
  return {
    id,
    folderName: `挂布${id}`,
    sku: `A-${id}`,
    title: "Sample",
    imageCount: 3,
    issues: [],
    coverImageId: null,
    route: "direct",
    blockers,
  };
}

const plan: PublishPlan = {
  resumeBatchId: 12,
  planToken: "已核对",
  template: {
    shopId: "1",
    shopName: "店铺甲",
    site: "US",
    siteName: "美国",
    shopTemplate: "",
    productTemplate: "",
    skuTemplate: "",
    freightTemplate: "",
    warehouse: "",
    sizeChart: "",
    madeIn: "",
    stock: "",
  },
  items: [row(9, ["图片有误"]), row(3)],
};

describe("发布批次续跑", () => {
  it("只重新核对可继续的未开始款，保留原顺序，提交时另排除本次跳过款", () => {
    expect(resumeIds(batch)).toEqual([9, 3]);
    expect(checkResume({ ...batch, state: "interrupted" }, saved, plan)).toEqual([9, 3]);
    expect(publishBatch(plan.items).readyIds).toEqual([3]);
  });

  it.each([
    { ...batch, state: "running" as const },
    { ...batch, resumable: 3 },
    { ...batch, total: 10 },
    { ...batch, items: [item(3, "pending"), item(3, "pending")], total: 2 },
    { ...batch, items: [{ ...item(3, "pending"), round: 1 }, item(9, "pending")], total: 2 },
    { ...batch, items: [{ ...item(3, "unknown"), resumable: true }, item(9, "pending")], total: 2 },
  ])("拒绝不一致的原批次明细 %#", (invalid) => {
    expect(() => resumeIds(invalid)).toThrow("刷新");
  });

  it("阻止未保存的修改和在途排图，只检查本轮候选款", () => {
    expect(() => checkResume(batch, { ...saved, drafts: { 9: {} } })).toThrow("挂布9");
    expect(() => checkResume(batch, { ...saved, savingIds: [3] })).toThrow("正在保存");
    expect(() => checkResume(batch, { ...saved, reorderingIds: [9] }, plan)).toThrow("正在保存");
    expect(
      checkResume(batch, { ...saved, drafts: { 5: {}, 11: {} }, savingIds: [2] }, plan),
    ).toEqual([9, 3]);
  });

  it.each([
    { ...plan, resumeBatchId: undefined },
    { ...plan, resumeBatchId: 13 },
    { ...plan, planToken: "" },
    { ...plan, template: { ...plan.template, shopId: "2" } },
    { ...plan, template: { ...plan.template, site: "UK" } },
    { ...plan, items: [row(3), row(9)] },
    { ...plan, items: [row(3)] },
  ])("原批次、目标或顺序不符时不能继续 %#", (invalid) => {
    expect(() => checkResume(batch, saved, invalid)).toThrow("原批次");
  });
});

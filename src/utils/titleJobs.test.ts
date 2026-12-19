import { describe, expect, it, vi } from "vitest";

import { call } from "@/api/client";
import {
  applyTitles,
  cancelTitles,
  getTitleCover,
  planTitles,
  readTitles,
  startTitles,
} from "@/api/titleJobs";
import type { BatchItem } from "@/stores/products";
import type { TitleJob, TitlePlan } from "@/types/titleJobs";

import {
  checkTitleProgress,
  checkTitleReceipt,
  titleEdits,
  titleError,
  titleRequestIds,
  titleText,
} from "./titleJobs";

vi.mock("@/api/client", () => ({ call: vi.fn() }));

const batch: BatchItem[] = [8, 2, 6, 1].map((id) => ({
  id,
  title: id === 2 ? "Already set" : "",
  sku: "M" + id,
  coverImageId: 100 + id,
  imageCount: 3,
}));
const plan: TitlePlan = {
  planId: "p1",
  baseUrl: "https://example.invalid/v1",
  model: "测试模型",
  ready: true,
  maxLength: 120,
  batchLimit: 2,
  items: batch.map(({ id, title, coverImageId }) => ({
    id,
    folderName: "款式 " + id,
    coverImageId,
    reason: title ? "保留已有标题" : id === 1 ? "超过本批上限" : "",
  })),
};
const ready = [8, 6];
const suggestion = { id: 8, title: "A Table Runner", error: "" };
const job: TitleJob = {
  jobId: "j1",
  state: "running",
  done: 1,
  total: 2,
  error: "",
  items: [suggestion],
};

describe("补标题发送范围", () => {
  it("只发送本次勾选中缺标题且未超过上限的款式，沿用勾选顺序", () => {
    expect(titleRequestIds(plan, batch)).toEqual(ready);
  });

  it("服务未配置时不能发送商品图", () => {
    expect(titleRequestIds({ ...plan, ready: false, model: "" }, batch)).toEqual([]);
  });

  it("不能把已有标题、未勾选款或已换首图的款式带到确认页", () => {
    const [first, ...rest] = batch;
    for (const patch of [{ title: "Edited" }, { id: 7 }, { coverImageId: 10 }]) {
      expect(() => titleRequestIds(plan, [{ ...first, ...patch }, ...rest])).toThrow("不符");
    }
    expect(() => titleRequestIds(plan, batch.slice(1))).toThrow("不符");
    expect(() => titleRequestIds(plan, [...batch].reverse())).toThrow("不符");
  });

  it.each([
    { planId: "" },
    { batchLimit: 1 },
    { batchLimit: 51 },
    { model: "" },
    { maxLength: 251 },
  ])("拦截无效配置 %o", (patch) => {
    expect(() => titleRequestIds({ ...plan, ...patch }, batch)).toThrow();
  });

  it("进度查询、取消和写入复用任务编号，发起生成只传计划和可发编号", async () => {
    const draft = [{ id: 8, title: "Edited" }];
    await planTitles(batch.map((row) => row.id));
    await startTitles(plan.planId, ready);
    await readTitles(job.jobId);
    await cancelTitles(job.jobId);
    await applyTitles(job.jobId, draft);
    expect(vi.mocked(call).mock.calls).toEqual([
      ["titles.plan", { ids: [8, 2, 6, 1] }],
      ["titles.start", { planId: "p1", ids: ready }],
      ["titles.status", { jobId: "j1" }],
      ["titles.cancel", { jobId: "j1" }],
      ["titles.apply", { jobId: "j1", items: draft }],
    ]);
  });
});

describe("本地首图核对", () => {
  it("只按计划和商品编号读取 JPEG，不发起生成", async () => {
    vi.mocked(call).mockClear();
    const jpeg = "data:image/jpeg;base64,/9j/2Q==";
    vi.mocked(call).mockResolvedValueOnce(jpeg);
    await expect(getTitleCover("plan-2", 6)).resolves.toBe(jpeg);
    expect(vi.mocked(call).mock.calls).toEqual([["titles.cover", { planId: "plan-2", id: 6 }]]);
  });

  it.each([
    "https://example.invalid/cover",
    "data:image/jpeg;base64,",
    "data:image/png;base64,abcd",
  ])("不允许将 %s 作为计划首图加载", async (url) => {
    vi.mocked(call).mockResolvedValueOnce(url);
    await expect(getTitleCover("plan-1", 8)).rejects.toThrow("首图预览");
  });
});

describe("生成进度与审核写入", () => {
  it("拒绝旧任务、顺序不符、进度倒退或缺少结果", () => {
    for (const patch of [
      { jobId: "another" },
      { total: 3 },
      { items: [{ ...suggestion, id: 6 }] },
      { done: 0, items: [] },
      { done: 2 },
      { state: "completed" as const },
    ]) {
      expect(() => checkTitleProgress({ ...job, ...patch }, ready, job)).toThrow();
    }
  });

  it.each(["failed", "cancelled"] as const)("状态为 %s 时已有建议仍可修改和选用", (state) => {
    const partial = { ...job, state };
    expect(() => checkTitleProgress(partial, ready, job)).not.toThrow();
    expect(titleEdits(partial, new Set(), {})).toEqual([]);
    expect(titleEdits(partial, new Set([8]), { 8: "  Edited\n Title  " })).toEqual([
      { id: 8, title: "Edited Title" },
    ]);
  });

  it("单款失败后不能通过编辑伪造结果，清空标题也不回退到原建议", () => {
    const failed = { id: 6, title: "", error: "服务错误" };
    const partial = { ...job, items: [suggestion, failed], done: 2 };
    expect(titleEdits(partial, new Set(ready), { 8: "", 6: "Other" })).toEqual([
      { id: 8, title: "" },
    ]);
  });

  it("折叠空白后按 Unicode 字符计数", () => {
    expect(titleText("  Blue\t Cushion\n ")).toBe("Blue Cushion");
    expect(titleError("A  🌿", 3)).toBe("");
    expect(titleError("A  🌿", 2)).toContain("超出 1");
  });

  it.each(["  ", "123", "Blue 中文", "A\u200b"])("提示不合规标题 %s", (text) => {
    expect(titleError(text, 250)).not.toBe("");
  });

  it("核对已保存和跳过之和，重复、错款和缺失时不显示成功", () => {
    const submitted = [suggestion, { id: 6, title: "Another" }];
    const skipped = [{ id: 6, reason: "已有文件" }];
    expect(() => checkTitleReceipt({ saved: [8], skipped }, submitted)).not.toThrow();
    for (const saved of [[], [6], [2], [8, 6]]) {
      expect(() => checkTitleReceipt({ saved, skipped }, submitted)).toThrow();
    }
  });
});

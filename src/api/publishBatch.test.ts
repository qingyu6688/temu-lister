import { beforeEach, describe, expect, it, vi } from "vitest";

import { startBatch } from "./batch";
import { call } from "./client";
import { exportPublishBatch, getPublishBatch, listPublishBatches, startPublish } from "./publish";

vi.mock("./client");

beforeEach(() => {
  vi.resetAllMocks();
});

describe("发布批次接口", () => {
  it("本机明细、整批导出和续跑核对使用原批次编号，不启动队列", async () => {
    await listPublishBatches();
    await getPublishBatch(12);
    await exportPublishBatch(12, "本批.csv");
    await startBatch("plan", [3, 1], "", 12);
    expect(vi.mocked(call).mock.calls).toEqual([
      ["publish.batches"],
      ["publish.batch", { batchId: 12 }],
      ["publish.exportBatch", { batchId: 12, path: "本批.csv" }],
      ["batch.start", { kind: "plan", ids: [3, 1], path: "", resumeBatchId: 12 }],
    ]);
  });

  it("续跑提交带批次号，原有校验与普通提交不传该字段", async () => {
    await startBatch("plan", [3], "");
    await startPublish([3], "店铺甲", "US", "凭据");
    await startPublish([3], "店铺甲", "US", "续跑凭据", 8);
    expect(vi.mocked(call).mock.calls).toStrictEqual([
      ["batch.start", { kind: "plan", ids: [3], path: "" }],
      ["publish.start", { ids: [3], shopId: "店铺甲", site: "US", planToken: "凭据" }],
      [
        "publish.start",
        { ids: [3], shopId: "店铺甲", site: "US", planToken: "续跑凭据", resumeBatchId: 8 },
      ],
    ]);
  });
});

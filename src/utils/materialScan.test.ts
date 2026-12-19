import { beforeEach, describe, expect, it, vi } from "vitest";

import { acceptMaterials, inspectMaterials } from "@/api/materials";
import type { MaterialReview } from "@/types/materials";

import {
  afterMaterialAcceptance,
  groupMaterials,
  inspectMaterialRow,
  scanMaterials,
} from "./materialScan";

vi.mock("@/api/materials");

const batch = [6, 4, 8].map((id) => ({ id, folderName: `款式${id}`, sku: String(id) }));
const size = { width: 800, height: 800, sizeBytes: 12000 };
const review: MaterialReview = {
  ...batch[0],
  title: "Cotton",
  nextTitle: "Linen",
  fileTitle: "Linen",
  manualTitle: false,
  changed: true,
  canAccept: true,
  token: "preview",
  legacy: false,
  protected: false,
  issues: [],
  images: [{ name: "a.jpg", kind: "replaced", before: size, after: size }],
  history: [],
};
const inspect = vi.mocked(inspectMaterials);
const ready = (): string => "";
const progress = vi.fn();
let controller: AbortController;

beforeEach(() => {
  controller = new AbortController();
  vi.resetAllMocks();
  inspect.mockImplementation(async (id) => ({ ...review, id }));
});

describe("批量核对素材", () => {
  it("逐款读取指定范围，保留变化摘要，不带回采纳凭据、图片或历史", async () => {
    const { rows } = await scanMaterials(batch, controller.signal, ready, progress);
    expect(inspect.mock.calls).toEqual([[6], [4], [8]]);
    expect(progress.mock.calls).toEqual([[1], [2], [3]]);
    expect(rows[0]).toEqual({
      ...batch[0],
      status: "changed",
      summary: "标题变更 · 同名替换 1",
    });
    expect(acceptMaterials).not.toHaveBeenCalled();
  });

  it("开始前停止，不发送首个请求", async () => {
    controller.abort();
    expect(await scanMaterials(batch, controller.signal, ready, progress)).toEqual({
      rows: [],
      issue: "",
    });
    expect(inspect).not.toHaveBeenCalled();
  });

  it("当前款还未返回时停止，等待这一款并不再读取下一款", async () => {
    let complete!: (result: MaterialReview) => void;
    inspect.mockReturnValueOnce(
      new Promise((resolve) => {
        complete = resolve;
      }),
    );
    const job = scanMaterials(batch, controller.signal, ready, progress);
    expect(inspect).toHaveBeenCalledTimes(1);
    expect(progress).not.toHaveBeenCalled();
    controller.abort();
    complete(review);
    expect((await job).rows.map(({ id }) => id)).toEqual([6]);
    expect(inspect).toHaveBeenCalledTimes(1);
  });

  it("途中范围变更，停止后续扫描并说明原因", async () => {
    const check = vi.fn().mockReturnValueOnce("").mockReturnValue("范围已变");
    const report = await scanMaterials(batch, controller.signal, check, progress);
    expect(report.issue).toBe("范围已变");
    expect(report.rows).toHaveLength(1);
    expect(inspect).toHaveBeenCalledTimes(1);
  });

  it("最后一款在途时出现草稿，仍应提示重新核对", async () => {
    const check = vi.fn().mockReturnValueOnce("").mockReturnValue("未保存");
    const report = await scanMaterials(batch.slice(0, 1), controller.signal, check, progress);
    expect(report.issue).toBe("未保存");
    expect(report.rows).toHaveLength(1);
  });

  it("单款失败不影响后续，变化和异常可分别筛选", async () => {
    inspect.mockRejectedValueOnce(new Error("文件夹失效"));
    inspect.mockResolvedValueOnce({ ...review, id: 4, nextTitle: review.title, changed: false });
    const { rows } = await scanMaterials(batch, controller.signal, ready, progress);
    const groups = groupMaterials(rows);
    expect(groups.changed.map(({ id }) => id)).toEqual([8]);
    expect(groups.error).toEqual([{ ...batch[0], status: "error", summary: "文件夹失效" }]);
    expect(groups.all.map(({ id }) => id)).toEqual([8, 6, 4]);
    expect(rows.map(({ id }) => id)).toEqual([6, 4, 8]);
  });

  it("阻断问题优先于变更摘要，未建立记录的旧商品也需核对", async () => {
    inspect.mockResolvedValueOnce({ ...review, issues: ["首图损坏", "图片已移走"] });
    inspect.mockResolvedValueOnce({ ...review, canAccept: false });
    inspect.mockResolvedValueOnce({ ...review, legacy: true });
    const { rows } = await scanMaterials(batch, controller.signal, ready, progress);
    expect(rows[0]).toMatchObject({ status: "error", summary: "首图损坏 等 2 项" });
    expect(rows[1].status).toBe("error");
    expect(rows[2].summary).toContain("待建立比对记录");
  });

  it("抛出字符串错误时提示原本的错误信息", async () => {
    inspect.mockRejectedValueOnce("后端未启动");
    expect(await inspectMaterialRow(batch[0])).toMatchObject({
      status: "error",
      summary: "后端未启动",
    });
  });

  it("采纳后只更新刚采纳的款式，不能把其他商品带入审核范围", () => {
    const current = batch.map((item) => ({ ...item, sku: "新货号" }));
    const visible = [...current, { ...current[0], id: 10 }];
    const updated = afterMaterialAcceptance(batch, 4, visible, new Set([4, 6, 8, 10]));
    expect(updated).toEqual([batch[0], current[1], batch[2]]);
    expect(afterMaterialAcceptance(batch, 4, visible, new Set([6, 8]))).toEqual([
      batch[0],
      batch[2],
    ]);
    expect(afterMaterialAcceptance(batch, 6, current.slice(1), new Set([4, 6, 8]))).toEqual(
      batch.slice(1),
    );
  });
});

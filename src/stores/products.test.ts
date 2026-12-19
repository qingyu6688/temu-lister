import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/products";
import type { ProductDetail } from "@/types";

import { getBatchIssue, getSelectionIssue, selectBatchItems, useProductStore } from "./products";

vi.hoisted(() => {
  vi.stubGlobal("localStorage", { getItem: () => null });
});
vi.mock("@/api/products");
vi.mock("./toast", () => ({ showError: vi.fn() }));

const first: ProductDetail = {
  id: 1,
  folderName: "挂布一",
  folderPath: "挂布一",
  title: "Forest",
  titleSource: "file",
  sku: "A",
  images: [],
  imageCount: 0,
  coverImageId: null,
  canReorder: true,
  collectBoxId: "",
  status: "pending_config",
  issues: [],
  updatedAt: "",
};
const second = { ...first, id: 2, folderName: "挂布二", sku: "B" };
const edited = { title: "Lake", sku: "A-01" };
const state = useProductStore.getState;

beforeEach(() => {
  vi.resetAllMocks();
  useProductStore.setState({
    ...useProductStore.getInitialState(),
    detail: first,
    items: [first, second],
    checked: new Set([first.id]),
  });
});

describe("批量预览、导出和发布前的草稿检查", () => {
  it.each([
    { title: "Mountain", sku: first.sku },
    { title: first.title, sku: "A-02" },
  ])("仅修改标题或货号也必须先保存或还原，定位到具体款式", (draft) => {
    const batch = selectBatchItems(state().items, state().checked);
    expect(getBatchIssue(batch)).toBeNull();
    state().setDraft(first.id, draft);
    expect(getBatchIssue(batch)).toMatchObject({
      id: first.id,
      message: expect.stringMatching(/挂布一.*保存或还原/),
    });
    expect(api.updateProduct).not.toHaveBeenCalled();
    expect(state().drafts[first.id]).toEqual(draft);
    state().discardDraft(first.id);
    expect(getBatchIssue(batch)).toBeNull();
  });

  it("忽略未勾选和筛选外已勾选的草稿", () => {
    state().setDraft(second.id, edited);
    expect(getBatchIssue([first])).toBeNull();
    state().checkAll();
    expect(getBatchIssue([first, second])?.id).toBe(second.id);
    useProductStore.setState({ items: [first] });
    expect(getBatchIssue([first])).toBeNull();
    expect(state().drafts[second.id]).toEqual(edited);
  });

  it("等待期间勾选集合或已保存内容变化，原结果不能用于导出或提交", () => {
    const batch = [first];
    expect(getBatchIssue(batch)).toBeNull();
    state().checkAll();
    expect(getBatchIssue(batch)?.message).toContain("勾选");
    state().toggle(second.id);
    useProductStore.setState({ items: [{ ...first, ...edited }] });
    expect(getBatchIssue(batch)?.message).toContain("标题或货号已变化");
  });
});

describe("保存单款草稿", () => {
  it("保存完成后允许重新预览，旧的确认结果失效", async () => {
    const saved = { ...first, ...edited };
    vi.mocked(api.updateProduct).mockResolvedValue(saved);
    vi.mocked(api.listProducts).mockResolvedValue([saved]);
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    state().setDraft(first.id, edited);
    expect(await state().save()).toBe(true);
    expect(state().drafts[first.id]).toBeUndefined();
    expect(getBatchIssue([first])).not.toBeNull();
    expect(getBatchIssue([saved])).toBeNull();
  });

  it("保存中继续输入并切换商品，保留新草稿且不覆盖当前详情", async () => {
    const saved = { ...first, ...edited };
    vi.mocked(api.updateProduct).mockResolvedValue(saved);
    vi.mocked(api.listProducts).mockResolvedValue([saved, second]);
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    state().setDraft(first.id, edited);
    const pending = state().save();
    expect(getBatchIssue([first])?.message).toContain("正在保存");
    const next = { title: first.title, sku: first.sku };
    state().setDraft(first.id, next);
    useProductStore.setState({ detail: second });
    await pending;
    expect(state().detail).toBe(second);
    expect(state().drafts[first.id]).toEqual(next);
    expect(getBatchIssue([saved])?.id).toBe(first.id);
    expect(api.updateProduct).toHaveBeenCalledTimes(1);
  });
});

describe("筛选与批量操作范围", () => {
  it("新筛选未返回或读取失败时都不能处理上一次结果", async () => {
    vi.mocked(api.listProducts).mockRejectedValueOnce(new Error("读取失败"));
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    state().setFilter({ query: second.sku });
    expect(state().items).toEqual([]);
    expect(getSelectionIssue([first.id])).toContain("正在读取");
    await vi.waitFor(() => expect(state().loading).toBe(false));
    expect(state().loadError).toBe("读取失败");
    expect(getBatchIssue([first])?.message).toContain("重新读取");
    vi.mocked(api.listProducts).mockResolvedValue([second]);
    await state().load();
    expect(state().loadError).toBe("");
    expect(state().detail).toBeNull();
    expect(getSelectionIssue([first.id])).toContain("勾选");
  });

  it("旧查询晚到的失败不影响已经返回的新结果", async () => {
    let rejectOld!: (reason: Error) => void;
    const previous = new Promise<ProductDetail[]>((_, reject) => {
      rejectOld = reject;
    });
    vi.mocked(api.listProducts).mockReturnValueOnce(previous).mockResolvedValue([second]);
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    const stale = state().load();
    await state().load();
    rejectOld(new Error("旧结果"));
    await stale;
    expect(state().items).toEqual([second]);
    expect(state().loadError).toBe("");
  });

  it("取消当前全选保留筛选外勾选，删除确认不能偷换成同数量的另一款", () => {
    state().checkAll();
    useProductStore.setState({ items: [second] });
    expect(getSelectionIssue([first.id])).toContain("勾选");
    state().clearVisible();
    expect([...state().checked]).toEqual([first.id]);
    state().toggle(first.id);
    expect([...state().checked]).toEqual([first.id]);
    state().clearChecked();
    expect(state().checked.size).toBe(0);
  });

  it("重导保留原图 ID 也要使已挂载的缩略图过期", async () => {
    vi.mocked(api.importProducts).mockResolvedValue({ created: 0, updated: 1, warnings: [] });
    vi.mocked(api.listProducts).mockResolvedValue([first]);
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    vi.mocked(api.getProduct).mockResolvedValue(first);
    const before = state().thumbRevision;
    await state().importFolder("商品图", "");
    expect(state().thumbRevision).toBe(before + 1);
  });
});

describe("核对素材后刷新商品", () => {
  it("同名替换刷新图片及详情，保留筛选外的草稿", async () => {
    const refreshed = { ...first, title: "New version", reviewPending: false };
    state().setDraft(second.id, edited);
    vi.mocked(api.listProducts).mockResolvedValue([refreshed]);
    vi.mocked(api.getProductCounts).mockResolvedValue({ ...state().counts, reviewPending: 0 });
    vi.mocked(api.getProduct).mockResolvedValue(refreshed);
    const before = state().thumbRevision;
    await state().refreshMaterials();
    expect(state().detail).toEqual(refreshed);
    expect(state().thumbRevision).toBe(before + 1);
    expect(state().drafts[second.id]).toEqual(edited);
    expect(state().counts.reviewPending).toBe(0);
  });

  it("待核对筛选下采纳后当前款离开列表，不复用旧详情", async () => {
    useProductStore.setState({ status: "material_pending" });
    vi.mocked(api.listProducts).mockResolvedValue([second]);
    vi.mocked(api.getProductCounts).mockResolvedValue({ ...state().counts, reviewPending: 1 });
    await state().refreshMaterials();
    expect(api.listProducts).toHaveBeenCalledWith("", "material_pending");
    expect(state().detail).toBeNull();
    expect(state().items).toEqual([second]);
    expect(api.getProduct).not.toHaveBeenCalled();
  });
});

describe("图片排序", () => {
  const images = [1, 2, 3].map((id) => ({
    id,
    fileName: String(id),
    path: String(id),
    width: 900,
    height: 900,
    sizeBytes: 1000,
  }));
  const original = { ...first, images, imageCount: 3, coverImageId: 1 };
  const reordered = { ...original, images: [images[1], images[0], images[2]], coverImageId: 2 };

  it("同款连续排图串行写入，第二次失败时退到最晚成功的顺序", async () => {
    useProductStore.setState({ detail: original, items: [original] });
    let complete!: (value: ProductDetail) => void;
    const pending = new Promise<ProductDetail>((resolve) => {
      complete = resolve;
    });
    vi.mocked(api.reorderProductImages)
      .mockReturnValueOnce(pending)
      .mockRejectedValueOnce(new Error("排序失败"));
    vi.mocked(api.listProducts).mockResolvedValue([reordered]);
    vi.mocked(api.getProductCounts).mockResolvedValue(state().counts);
    const p1 = state().reorder([2, 1, 3]);
    const p2 = state().reorder([3, 2, 1]);
    await Promise.resolve();
    expect(api.reorderProductImages).toHaveBeenCalledTimes(1);
    expect(state().detail?.coverImageId).toBe(3);
    expect(getBatchIssue([original])?.message).toContain("正在保存");
    complete(reordered);
    await Promise.all([p1, p2]);
    expect(api.reorderProductImages).toHaveBeenNthCalledWith(2, first.id, [3, 2, 1]);
    expect(state().detail?.images.map((image) => image.id)).toEqual([2, 1, 3]);
    expect(getBatchIssue([original])?.message).toContain("首图");
    expect(getBatchIssue([reordered])).toBeNull();
    expect(state().reorderingIds).toEqual([]);
  });
});

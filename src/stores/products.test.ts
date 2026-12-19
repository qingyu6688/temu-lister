import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/products";
import type { ProductDetail } from "@/types";

import { getBatchIssue, selectBatchItems, useProductStore } from "./products";

vi.hoisted(() => {
  vi.stubGlobal("localStorage", { getItem: () => null });
});
vi.mock("@/api/products");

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

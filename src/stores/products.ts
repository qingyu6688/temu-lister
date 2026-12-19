import { create } from "zustand";

import { clearThumbCache } from "@/api/images";
import * as api from "@/api/products";
import type {
  ImportResult,
  ProductCounts,
  ProductDetail,
  ProductFilter,
  ProductSummary,
} from "@/types";
import { messageOf } from "@/utils/errors";

import { showError } from "./toast";

export type ProductView = "grid" | "list";

const VIEW_STORAGE_KEY = "lister.productView";

export interface Draft {
  title: string;
  sku: string;
}

interface ProductState {
  items: ProductSummary[];
  counts: ProductCounts;
  loaded: boolean;
  loading: boolean;
  loadError: string;
  thumbRevision: number;
  query: string;
  status: ProductFilter;
  checked: ReadonlySet<number>;
  detail: ProductDetail | null;
  view: ProductView;
  /** 还没保存的修改，按商品保留，切换商品时不会丢 */
  drafts: Readonly<Record<number, Draft>>;
  savingIds: readonly number[];
  reorderingIds: readonly number[];

  load: () => Promise<void>;
  /** 批量操作后同时刷新列表和右侧详情 */
  reload: () => Promise<void>;
  refreshMaterials: () => Promise<void>;
  setFilter: (filter: { query?: string; status?: ProductFilter }) => void;
  open: (id: number) => Promise<void>;
  close: () => void;
  setView: (view: ProductView) => void;
  toggle: (id: number) => void;
  checkAll: () => void;
  clearVisible: () => void;
  clearChecked: () => void;
  setDraft: (id: number, draft: Draft) => void;
  discardDraft: (id: number) => void;
  save: () => Promise<boolean>;
  reorder: (imageIds: number[]) => Promise<void>;
  importFolder: (path: string, titleCsv: string) => Promise<ImportResult>;
  remove: (ids: number[]) => Promise<number>;
}

const EMPTY_COUNTS: ProductCounts = {
  total: 0,
  images: 0,
  templateReady: false,
  byStatus: {
    pending_config: 0,
    needs_fix: 0,
    created: 0,
    create_failed: 0,
    create_unknown: 0,
    submitting: 0,
    submitted: 0,
    processing: 0,
    published: 0,
    publish_failed: 0,
    publish_unknown: 0,
  },
};

function omit(drafts: ProductState["drafts"], ids: number[]) {
  return Object.fromEntries(Object.entries(drafts).filter(([id]) => !ids.includes(Number(id))));
}

export const useProductStore = create<ProductState>((set, get) => {
  let loadSequence = 0;
  let openSequence = 0;
  // 同款排图按操作顺序写入。不同款互不等待，失败时只回退到最后一次确认的顺序。
  const orders = new Map<number, Promise<ProductDetail>>();

  return {
    items: [],
    counts: EMPTY_COUNTS,
    loaded: false,
    loading: false,
    loadError: "",
    thumbRevision: 0,
    query: "",
    status: "",
    checked: new Set(),
    detail: null,
    view: localStorage.getItem(VIEW_STORAGE_KEY) === "grid" ? "grid" : "list",
    drafts: {},
    savingIds: [],
    reorderingIds: [],

    load: async () => {
      const sequence = ++loadSequence;
      const { query, status } = get();
      set({ loading: true, loadError: "" });
      try {
        const [items, counts] = await Promise.all([
          api.listProducts(query, status),
          api.getProductCounts(),
        ]);
        // 输入快时先发的请求可能后到，只认最后一次
        if (sequence !== loadSequence) return;
        const { detail } = get();
        const visible = detail && items.some((item) => item.id === detail.id);
        set({ items, counts, loaded: true, loading: false, detail: visible ? detail : null });
      } catch (error) {
        if (sequence !== loadSequence) return;
        set({
          items: [],
          detail: null,
          loaded: true,
          loading: false,
          loadError: messageOf(error) || "商品读取失败",
        });
      }
    },

    reload: async () => {
      const sequence = openSequence;
      await get().load();
      const { detail, loading, loadError } = get();
      if (detail && !loading && !loadError && sequence === openSequence && !orders.has(detail.id)) {
        await get().open(detail.id);
      }
    },

    setFilter: (filter) => {
      openSequence++;
      set({ ...filter, items: [], detail: null, loading: true, loadError: "" });
      void get().load();
    },

    open: async (id) => {
      const sequence = ++openSequence;
      try {
        const pending = orders.get(id);
        if (pending) await pending;
        if (sequence !== openSequence) return;
        const detail = await api.getProduct(id);
        if (sequence === openSequence && get().items.some((item) => item.id === id)) {
          set({ detail });
        }
      } catch (error) {
        if (sequence === openSequence) showError(error);
      }
    },

    close: () => {
      // 让还没返回的详情请求失效，避免关掉后又弹出来
      openSequence++;
      set({ detail: null });
    },

    setView: (view) => {
      localStorage.setItem(VIEW_STORAGE_KEY, view);
      set({ view });
    },

    toggle: (id) => {
      if (!get().items.some((item) => item.id === id)) return;
      const checked = new Set(get().checked);
      if (!checked.delete(id)) checked.add(id);
      set({ checked });
    },

    checkAll: () => {
      const { items, checked, loading, loadError } = get();
      if (loading || loadError) return;
      set({ checked: new Set([...checked, ...items.map((item) => item.id)]) });
    },

    clearVisible: () => {
      const { checked, items } = get();
      const remaining = new Set(checked);
      for (const item of items) remaining.delete(item.id);
      set({ checked: remaining });
    },

    clearChecked: () => set({ checked: new Set() }),

    setDraft: (id, draft) => set((state) => ({ drafts: { ...state.drafts, [id]: draft } })),

    discardDraft: (id) => {
      if (!get().savingIds.includes(id)) set((state) => ({ drafts: omit(state.drafts, [id]) }));
    },

    save: async () => {
      const { detail, drafts } = get();
      const draft = detail && drafts[detail.id];
      if (!detail || !draft) return true;
      const { id } = detail;
      if (get().savingIds.includes(id)) return false;
      set((state) => ({ savingIds: [...state.savingIds, id] }));
      try {
        const saved = await api.updateProduct(id, draft.title, draft.sku);
        set((state) => {
          // 只清理本次提交的草稿，保留请求期间继续输入的内容。
          const current = state.drafts[id];
          const unchanged =
            current === draft || (current?.title === saved.title && current.sku === saved.sku);
          return {
            drafts: unchanged ? omit(state.drafts, [id]) : state.drafts,
            detail:
              state.detail?.id === id
                ? { ...saved, images: state.detail.images, coverImageId: state.detail.coverImageId }
                : state.detail,
          };
        });
        await get().load();
        return !get().drafts[id];
      } catch (error) {
        showError(error);
        return false;
      } finally {
        set((state) => ({ savingIds: state.savingIds.filter((value) => value !== id) }));
      }
    },

    reorder: async (imageIds) => {
      const previous = get().detail;
      if (!previous?.canReorder) return;
      const { id } = previous;
      const byId = new Map(previous.images.map((image) => [image.id, image]));
      const images = imageIds.flatMap((imageId) => byId.get(imageId) ?? []);
      const pending = orders.get(id) ?? Promise.resolve(previous);
      const next = pending.then(async (confirmed) => {
        try {
          return await api.reorderProductImages(id, imageIds);
        } catch (error) {
          showError(error);
          return confirmed;
        }
      });
      orders.set(id, next);
      set({
        detail: { ...previous, images, coverImageId: images[0]?.id ?? null },
        reorderingIds: [...orders.keys()],
      });
      const saved = await next;
      if (orders.get(id) !== next) return;
      orders.delete(id);
      const { detail } = get();
      if (detail?.id === id) {
        set({ detail: { ...detail, images: saved.images, coverImageId: saved.coverImageId } });
      }
      set({ reorderingIds: [...orders.keys()] });
      await get().load();
    },

    refreshMaterials: async () => {
      clearThumbCache();
      set((state) => ({ thumbRevision: state.thumbRevision + 1 }));
      await get().reload();
    },

    importFolder: async (path, titleCsv) => {
      const result = await api.importProducts(path, titleCsv);
      await get().refreshMaterials();
      return result;
    },

    remove: async (ids) => {
      const { deleted } = await api.deleteProducts(ids);
      set((state) => ({
        checked: new Set([...state.checked].filter((id) => !ids.includes(id))),
        drafts: omit(state.drafts, ids),
        detail: state.detail && ids.includes(state.detail.id) ? null : state.detail,
      }));
      await get().load();
      return deleted;
    },
  };
});

/** 批量操作只处理当前筛选结果里勾选的商品，避免误操作看不见的款式。 */
export const selectBatchItems = (
  items: ProductSummary[],
  checked: ReadonlySet<number>,
): ProductSummary[] => items.filter((item) => checked.has(item.id));

export const selectCheckedVisible = (
  items: ProductSummary[],
  checked: ReadonlySet<number>,
): number[] => selectBatchItems(items, checked).map((item) => item.id);

export type BatchItem = Pick<
  ProductSummary,
  "id" | "title" | "sku" | "coverImageId" | "imageCount"
>;

/** 删除和换首图也必须与打开对话框时的筛选范围一致。 */
export function getSelectionIssue(ids: readonly number[]): string | null {
  const { loading, loadError, items, checked, savingIds, reorderingIds } =
    useProductStore.getState();
  if (loading) return "正在读取商品，请稍后重试。";
  if (loadError) return "商品列表未能刷新，请重新读取后再操作。";
  const expected = new Set(ids);
  const current = selectBatchItems(items, checked);
  if (!ids.length || current.length !== ids.length || current.some(({ id }) => !expected.has(id))) {
    return "本次勾选的商品已变化，请重新核对后再试。";
  }
  const pending = current.find(({ id }) => savingIds.includes(id) || reorderingIds.includes(id));
  return pending ? `「${pending.folderName}」正在保存，请稍后重试。` : null;
}

/** 读取最新状态，避免等待预览、确认或选择导出路径时沿用旧的标题和货号。 */
export function getBatchIssue(
  batch: readonly BatchItem[],
): { message: string; id?: number } | null {
  const issue = getSelectionIssue(batch.map((item) => item.id));
  if (issue) return { message: issue };
  const { items, checked, drafts } = useProductStore.getState();
  const current = selectBatchItems(items, checked);
  const expected = new Map(batch.map((item) => [item.id, item]));

  const unsaved = current.filter(({ id }) => drafts[id]);
  if (unsaved.length) {
    const { id, folderName } = unsaved[0];
    const count = unsaved.length > 1 ? `等 ${unsaved.length} 款` : "";
    return {
      id,
      message: `「${folderName}」${count}的标题或货号有未保存的修改，请先在右侧保存或还原。`,
    };
  }
  const changed = current.some(({ id, title, sku }) => {
    const old = expected.get(id);
    return old?.title !== title || old.sku !== sku;
  });
  if (changed) return { message: "商品标题或货号已变化，请重新核对后再试。" };
  const imageChanged = current.some(({ id, coverImageId, imageCount }) => {
    const old = expected.get(id);
    return old?.coverImageId !== coverImageId || old.imageCount !== imageCount;
  });
  return imageChanged ? { message: "商品首图或图片数量已变化，请重新核对后再试。" } : null;
}

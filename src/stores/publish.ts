import { create } from "zustand";

import * as api from "@/api/publish";
import type { QueueState } from "@/types";

import { useProductStore } from "./products";
import { showError, showInfo } from "./toast";

const POLL_INTERVAL_MS = 800;

interface PublishState {
  queue: QueueState | null;
  syncing: boolean;
  /** 每次队列推进或同步后加一，任务列表据此刷新 */
  revision: number;
  start: (ids: number[], shopId: string, site: string) => Promise<void>;
  stop: () => Promise<void>;
  watch: () => Promise<void>;
  sync: () => Promise<void>;
  dismiss: () => void;
}

export const usePublishStore = create<PublishState>((set, get) => {
  let watching = false;

  const apply = (queue: QueueState) => {
    const changed = queue.done !== get().queue?.done || queue.running !== get().queue?.running;
    set((state) => ({ queue, revision: state.revision + (changed ? 1 : 0) }));
    if (changed) void useProductStore.getState().reload();
  };

  return {
    queue: null,
    syncing: false,
    revision: 0,

    start: async (ids, shopId, site) => {
      apply(await api.startPublish(ids, shopId, site));
      void get().watch();
    },

    stop: async () => {
      try {
        set({ queue: await api.stopPublish() });
      } catch (error) {
        showError(error);
      }
    },

    watch: async () => {
      if (watching) return;
      watching = true;
      try {
        for (;;) {
          const queue = await api.getQueue();
          // 从没发布过时不显示进度栏
          if (queue.total > 0) apply(queue);
          if (!queue.running) break;
          await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS));
        }
      } catch (error) {
        showError(error);
      } finally {
        watching = false;
      }
    },

    sync: async () => {
      set({ syncing: true });
      try {
        const { total, updated, added, complete } = await api.syncPublishRecords();
        const note = complete ? "" : "。记录较多，只核对了最近一部分";
        showInfo(`已核对 ${total} 条妙手记录，更新 ${updated}，新增 ${added}${note}`);
        set((state) => ({ revision: state.revision + 1 }));
        await useProductStore.getState().reload();
      } catch (error) {
        showError(error);
      } finally {
        set({ syncing: false });
      }
    },

    dismiss: () => set({ queue: null }),
  };
});

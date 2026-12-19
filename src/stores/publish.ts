import { create } from "zustand";

import * as api from "@/api/publish";
import type { QueueState } from "@/types";
import { messageOf } from "@/utils/errors";

import { useProductStore } from "./products";
import { showError, showInfo } from "./toast";

const POLL_INTERVAL_MS = 800;
const MAX_RETRY_MS = 8000;

interface PublishState {
  queue: QueueState | null;
  queueError: string;
  syncing: boolean;
  /** 每次队列推进或同步后加一，任务列表据此刷新 */
  revision: number;
  start: (
    ids: number[],
    shopId: string,
    site: string,
    planToken?: string,
    resumeBatchId?: number,
  ) => Promise<void>;
  stop: () => Promise<void>;
  watch: () => Promise<void>;
  sync: () => Promise<void>;
  dismiss: () => void;
}

export const usePublishStore = create<PublishState>((set, get) => {
  let watchSequence = 0;
  let starting = false;
  let stopping = false;

  const apply = (queue: QueueState) => {
    const previous = get().queue;
    const changed =
      (previous || queue.total > 0) &&
      (queue.batchId !== previous?.batchId ||
        queue.done !== previous?.done ||
        queue.running !== previous?.running ||
        queue.current !== previous?.current);
    set((state) => ({
      queue: queue.total > 0 ? queue : null,
      queueError: "",
      revision: state.revision + (changed ? 1 : 0),
    }));
    if (changed) void useProductStore.getState().reload();
  };

  return {
    queue: null,
    queueError: "",
    syncing: false,
    revision: 0,

    start: async (ids, shopId, site, planToken, resumeBatchId) => {
      if (resumeBatchId !== undefined && !planToken) {
        throw new Error("续跑确认信息不完整，请重新核对未开始款。");
      }
      if (starting || stopping || get().syncing || get().queue?.running || get().queueError) {
        throw new Error("请等待发布队列和回查结束，确认进度后再试。");
      }
      starting = true;
      try {
        apply(await api.startPublish(ids, shopId, site, planToken, resumeBatchId));
      } catch (error) {
        // 提交可能已经到达后端。恢复前只允许查询进度，不重试提交。
        set({ queueError: "正在重新核对发布进度" });
        throw error;
      } finally {
        starting = false;
        void get().watch();
      }
    },

    stop: async () => {
      if (stopping || get().queue?.stopping) return;
      stopping = true;
      try {
        const queue = await api.stopPublish();
        watchSequence++;
        apply(queue);
        if (queue.running) void get().watch();
      } catch (error) {
        showError(error);
      } finally {
        stopping = false;
      }
    },

    watch: async () => {
      // 重连只读取进度，绝不重发提交请求。停止、手动刷新会使旧请求失效。
      const sequence = ++watchSequence;
      let delay = POLL_INTERVAL_MS;
      while (sequence === watchSequence) {
        try {
          const queue = await api.getQueue();
          if (sequence !== watchSequence) return;
          apply(queue);
          if (!queue.running) return;
          delay = POLL_INTERVAL_MS;
        } catch (error) {
          if (sequence !== watchSequence) return;
          set({ queueError: messageOf(error) || "暂时无法读取发布进度" });
          delay = Math.min(delay * 2, MAX_RETRY_MS);
        }
        await new Promise((resolve) => setTimeout(resolve, delay));
      }
    },

    sync: async () => {
      if (get().syncing) return;
      if (starting || stopping || get().queue?.running || get().queueError) {
        showError("请先确认队列已经结束，再回查发布结果。");
        return;
      }
      set({ syncing: true });
      try {
        const { total, updated, added, complete } = await api.syncPublishRecords();
        const note = complete ? "" : "。记录较多，只核对了最近一部分";
        showInfo(`已核对 ${total} 条妙手记录，更新 ${updated}，新增 ${added}${note}`);
        set((state) => ({
          revision: state.revision + 1,
          // 回查后以任务表为准，不再显示上一批的待核对数。
          queue: state.queue?.running ? state.queue : null,
        }));
        await useProductStore.getState().reload();
      } catch (error) {
        showError(error);
      } finally {
        set({ syncing: false });
      }
    },

    dismiss: () => {
      if (!get().queue?.running && !get().queueError) set({ queue: null });
    },
  };
});

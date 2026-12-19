import { useEffect } from "react";
import { create } from "zustand";

import { getCoverDefaults, saveCoverDefaults } from "@/api/products";
import type { CoverDefaults } from "@/types";
import { messageOf } from "@/utils/errors";

interface CoverDefaultsState {
  rule: CoverDefaults | null;
  busy: boolean;
  error: string;
  load: () => Promise<void>;
  save: (rule: CoverDefaults) => Promise<void>;
}

export const useCoverDefaultsStore = create<CoverDefaultsState>((set, get) => {
  // 两个入口只展示后端已确认的设置，保存失败时保留原值。
  const request = async (next?: CoverDefaults): Promise<void> => {
    if (get().busy) return;
    set({ busy: true, error: "" });
    try {
      const rule = await (next ? saveCoverDefaults(next) : getCoverDefaults());
      set({ rule });
    } catch (error) {
      const action = next ? "保存" : "读取";
      set({ error: `默认主图${action}失败，${messageOf(error)}` });
    } finally {
      set({ busy: false });
    }
  };

  return {
    rule: null,
    busy: false,
    error: "",
    load: async () => {
      if (!get().rule) await request();
    },
    save: async (rule) => {
      if (get().rule) await request(rule);
    },
  };
});

export function useCoverDefaults(): CoverDefaultsState {
  const state = useCoverDefaultsStore();
  const load = state.load;
  useEffect(() => {
    void load();
  }, [load]);
  return state;
}

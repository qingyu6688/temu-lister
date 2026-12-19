import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/publish";
import type { QueueState } from "@/types";

import { usePublishStore } from "./publish";

const { reload } = vi.hoisted(() => ({ reload: vi.fn() }));
vi.mock("@/api/publish");
vi.mock("./products", () => ({ useProductStore: { getState: () => ({ reload }) } }));
vi.mock("./toast", () => ({ showError: vi.fn(), showInfo: vi.fn() }));

const state = usePublishStore.getState;
const running: QueueState = {
  running: true,
  stopping: false,
  total: 2,
  done: 1,
  accepted: 1,
  rejected: 0,
  unsent: 0,
  unknown: 0,
  skipped: 0,
  current: "挂布二",
  note: "",
};
const finished = { ...running, running: false, current: "", done: 2, accepted: 2 };

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers();
  usePublishStore.setState({ ...usePublishStore.getInitialState(), queue: running });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("队列状态", () => {
  it("读取失败后自动恢复，不重复提交，结束时刷新任务和商品", async () => {
    vi.mocked(api.getQueue)
      .mockRejectedValueOnce(new Error("连接断开"))
      .mockResolvedValueOnce(finished);
    const watch = state().watch();
    await vi.advanceTimersByTimeAsync(0);
    expect(state().queueError).toBe("连接断开");
    expect(state().queue?.running).toBe(true);
    await vi.advanceTimersToNextTimerAsync();
    await watch;
    expect(state().queueError).toBe("");
    expect(state().queue).toEqual(finished);
    expect(state().revision).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(api.startPublish).not.toHaveBeenCalled();
  });

  it("停止回执刷新任务，过期轮询不能把队列重新改回运行中", async () => {
    vi.mocked(api.getQueue).mockResolvedValue(running);
    vi.mocked(api.stopPublish).mockResolvedValue(finished);
    const stop = state().stop();
    const stale = state().watch();
    await Promise.all([stop, stale]);
    expect(state().queue?.running).toBe(false);
    expect(state().revision).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("队列运行时禁止回查，完成后只发起一次回查并刷新商品", async () => {
    vi.mocked(api.syncPublishRecords).mockResolvedValue({
      total: 2,
      updated: 2,
      added: 0,
      complete: true,
    });
    await state().sync();
    expect(api.syncPublishRecords).not.toHaveBeenCalled();
    usePublishStore.setState({ queue: finished });
    await Promise.all([state().sync(), state().sync()]);
    expect(api.syncPublishRecords).toHaveBeenCalledTimes(1);
    expect(state().syncing).toBe(false);
    expect(state().queue).toBeNull();
    expect(state().revision).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("模拟提交带上核对凭据，只提交一次", async () => {
    usePublishStore.setState({ queue: null });
    vi.mocked(api.startPublish).mockResolvedValue(running);
    vi.mocked(api.getQueue).mockResolvedValue(finished);
    await state().start([1, 2], "店铺甲", "US", "核对凭据");
    expect(api.startPublish).toHaveBeenCalledWith([1, 2], "店铺甲", "US", "核对凭据", undefined);
    expect(api.startPublish).toHaveBeenCalledTimes(1);
  });

  it("续跑需要核对凭据，明确带回批次编号且不重复提交", async () => {
    usePublishStore.setState({ queue: null });
    await expect(state().start([9], "店铺甲", "US", "", 15)).rejects.toThrow("确认信息");
    expect(api.startPublish).not.toHaveBeenCalled();
    vi.mocked(api.startPublish).mockResolvedValue({ ...running, batchId: 15 });
    vi.mocked(api.getQueue).mockResolvedValue({ ...finished, batchId: 15 });
    const pending = state().start([9], "店铺甲", "US", "核对凭据", 15);
    await expect(state().start([9], "店铺甲", "US", "核对凭据", 15)).rejects.toThrow("请等待");
    await pending;
    expect(api.startPublish).toHaveBeenCalledWith([9], "店铺甲", "US", "核对凭据", 15);
    expect(api.startPublish).toHaveBeenCalledTimes(1);
    expect(state().queue?.batchId).toBe(15);
  });

  it("提交回执丢失时查询进度，拦住重复点击", async () => {
    usePublishStore.setState({ queue: null });
    vi.mocked(api.startPublish).mockRejectedValueOnce(new Error("未收到回执"));
    vi.mocked(api.getQueue).mockResolvedValueOnce(finished);
    const first = state().start([1, 2], "店铺甲", "US");
    const duplicate = state().start([1, 2], "店铺甲", "US");
    await expect(duplicate).rejects.toThrow("请等待");
    await expect(first).rejects.toThrow("未收到回执");
    expect(api.startPublish).toHaveBeenCalledTimes(1);
    expect(api.getQueue).toHaveBeenCalledTimes(1);
    expect(state().queue).toEqual(finished);
  });
});

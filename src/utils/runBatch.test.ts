import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/batch";
import type { BatchReply } from "@/types/batch";
import { runBatch } from "@/utils/runBatch";

vi.mock("@/api/batch");
const row = {
  id: 9,
  title: "Sample",
  folderName: "A",
  sku: "A",
  imageCount: 3,
  coverImageId: 2,
  issues: [],
};
const running: BatchReply<"preview"> = {
  jobId: "job-1",
  kind: "preview",
  state: "running",
  phase: "checking",
  total: 1,
  done: 0,
  issues: 0,
  error: "",
  result: null,
};
const complete: BatchReply<"preview"> = { ...running, state: "completed", done: 1, result: [row] };
const exporting: BatchReply<"export"> = { ...running, kind: "export", result: null };
const cancelled: BatchReply<"preview"> = { ...running, state: "cancelled" };
const update = vi.fn();
let control: AbortController;

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  control = new AbortController();
  vi.mocked(api.startBatch).mockResolvedValue(running);
  vi.mocked(api.cancelBatch).mockResolvedValue(cancelled);
});
afterEach(() => {
  vi.useRealTimers();
});

describe("校验进度和取消", () => {
  it("只重试读取，不重复创建校验", async () => {
    vi.mocked(api.readBatch).mockRejectedValueOnce(new Error("断线")).mockResolvedValue(complete);
    const task = runBatch("preview", [9], "", control.signal, update);
    await vi.advanceTimersByTimeAsync(500);
    expect(await task).toEqual([row]);
    expect(api.startBatch).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledWith(running);
  });

  it("任务编号尚未返回时取消，收到编号后停止该批", async () => {
    const task = runBatch("preview", [9], "", control.signal, update);
    control.abort();
    expect(await task).toBeNull();
    expect(api.cancelBatch).toHaveBeenCalledWith("job-1");
    expect(api.readBatch).not.toHaveBeenCalled();
  });

  it("在途查询未返回也立即请求取消，忽略迟到的完成结果", async () => {
    let finish: ((value: BatchReply<"preview">) => void) | undefined;
    const slow = new Promise<BatchReply<"preview">>((resolve) => {
      finish = resolve;
    });
    vi.mocked(api.readBatch).mockReturnValueOnce(slow);
    const task = runBatch("preview", [9], "", control.signal, update);
    await vi.advanceTimersByTimeAsync(160);
    expect(api.readBatch).toHaveBeenCalledOnce();
    control.abort();
    expect(await task).toBeNull();
    expect(api.cancelBatch).toHaveBeenCalledOnce();
    finish?.(complete);
  });

  it("点击取消与完成同时到达时，不弹出发布确认页", async () => {
    vi.mocked(api.startBatch).mockResolvedValue({ ...running, kind: "plan", result: null });
    vi.mocked(api.cancelBatch).mockResolvedValue({
      ...running,
      kind: "plan",
      state: "completed",
      done: 1,
      result: null,
    });
    const task = runBatch("plan", [9], "", control.signal, update);
    control.abort();
    expect(await task).toBeNull();
  });

  it("续跑校验只发起一次，取消后不使用该批次的计划", async () => {
    vi.mocked(api.startBatch).mockResolvedValue({ ...running, kind: "plan", result: null });
    vi.mocked(api.cancelBatch).mockResolvedValue({ ...cancelled, kind: "plan", result: null });
    const task = runBatch("plan", [9], "", control.signal, update, 18);
    control.abort();
    expect(await task).toBeNull();
    expect(api.startBatch).toHaveBeenCalledWith("plan", [9], "", 18);
    expect(api.startBatch).toHaveBeenCalledOnce();
    expect(api.cancelBatch).toHaveBeenCalledWith("job-1");
  });

  it("写文件已开始时如实返回最终路径", async () => {
    vi.mocked(api.startBatch).mockResolvedValue(exporting);
    vi.mocked(api.cancelBatch).mockResolvedValue({ ...exporting, phase: "writing", done: 1 });
    vi.mocked(api.readBatch).mockResolvedValue({
      ...exporting,
      phase: "writing",
      done: 1,
      state: "completed",
      result: { path: "结果.json" },
    });
    const task = runBatch("export", [9], "结果.json", control.signal, update);
    control.abort();
    await vi.advanceTimersByTimeAsync(500);
    expect(await task).toEqual({ path: "结果.json" });
    expect(api.cancelBatch).toHaveBeenCalledTimes(1);
  });

  it("导出写入中持续断线时不误报取消成功", async () => {
    vi.mocked(api.startBatch).mockResolvedValue(exporting);
    vi.mocked(api.readBatch).mockRejectedValue(new Error("断线"));
    vi.mocked(api.cancelBatch).mockResolvedValue({ ...exporting, phase: "writing", done: 1 });
    const task = expect(runBatch("export", [9], "", control.signal, update)).rejects.toThrow(
      "检查目标文件",
    );
    await vi.advanceTimersByTimeAsync(1500);
    await task;
    expect(api.startBatch).toHaveBeenCalledOnce();
  });

  it.each([
    { ...complete, jobId: "old" },
    { ...complete, done: 0 },
    { ...complete, result: [] },
    { ...complete, result: [{ ...row, id: 8 }] },
  ])("不使用错批或缺失的结果 %#", async (reply) => {
    vi.mocked(api.readBatch).mockResolvedValue(reply);
    const task = expect(runBatch("preview", [9], "", control.signal, update)).rejects.toThrow();
    await vi.advanceTimersByTimeAsync(300);
    await task;
  });
});

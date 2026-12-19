import { describe, expect, it } from "vitest";

import type { PublishTask } from "@/types";

import { canReleaseTask, filterTasks } from "./tasks";

const task: PublishTask = {
  id: 1,
  productId: 1,
  title: "Blanket",
  sku: "Test-001",
  shopName: "店铺甲",
  siteName: "美国站",
  route: "direct",
  status: "publish_unknown",
  remoteTaskId: "",
  remoteStatus: "",
  canRelease: true,
  platformItemId: "",
  collectBoxId: "12345678",
  editUrl: "",
  message: "等待核对",
  checkedAt: "2026-12-19T10:03:00",
  updatedAt: "2026-12-19T10:00:00",
};

describe("发布任务筛选", () => {
  const failed: PublishTask = {
    ...task,
    id: 2,
    status: "publish_failed",
    remoteTaskId: "REMOTE-2",
    message: "库存为零",
  };
  const success: PublishTask = { ...task, id: 3, status: "published", platformItemId: "商品号3" };
  const tasks = [task, failed, success];

  it("搜索结果中的失败、待核对和已发布分别计数，保留原顺序", () => {
    expect(filterTasks(tasks, "  test-001  ", "failed")).toEqual({
      counts: { all: 3, failed: 1, unknown: 1, published: 1, processing: 0 },
      rows: [failed],
    });
    expect(filterTasks(tasks, "", "unknown").rows).toEqual([task]);
    expect(filterTasks(tasks, "12345678", "all").rows).toEqual(tasks);
    expect(filterTasks(tasks, "不存在", "all").counts.all).toBe(0);
  });

  it("展开前也能查到妙手编号、平台编号和长错误说明", () => {
    expect(filterTasks(tasks, "remote-2", "all").rows).toEqual([failed]);
    expect(filterTasks(tasks, "商品号3", "published").rows).toEqual([success]);
    expect(filterTasks(tasks, "库存", "failed").rows).toEqual([failed]);
  });
});

describe("人工解除锁定", () => {
  it("本机建箱后没有发布回执且后端已核实才允许解锁", () => {
    expect(canReleaseTask(task)).toBe(true);
    expect(canReleaseTask({ ...task, canRelease: false })).toBe(false);
    expect(canReleaseTask({ ...task, route: "synced" })).toBe(false);
    expect(canReleaseTask({ ...task, status: "submitted" })).toBe(false);
  });

  it("已有远端任务号、状态或商品号时即使可解锁标记过期也隐藏入口", () => {
    expect(canReleaseTask({ ...task, remoteTaskId: "42" })).toBe(false);
    expect(canReleaseTask({ ...task, remoteStatus: "未知" })).toBe(false);
    expect(canReleaseTask({ ...task, platformItemId: "567" })).toBe(false);
  });
});

import type { ProductStatus, PublishTask } from "@/types";

export const TASK_FILTERS = [
  { value: "all", label: "全部" },
  { value: "unknown", label: "待核对" },
  { value: "failed", label: "失败" },
  { value: "processing", label: "进行中" },
  { value: "published", label: "已发布" },
] as const;

export type TaskFilter = (typeof TASK_FILTERS)[number]["value"];

function taskGroup(status: ProductStatus): TaskFilter {
  switch (status) {
    case "create_unknown":
    case "publish_unknown":
      return "unknown";
    case "create_failed":
    case "publish_failed":
      return "failed";
    case "submitting":
    case "submitted":
    case "processing":
      return "processing";
    case "published":
      return "published";
    default:
      return "all";
  }
}

/** 先搜索，再统计每组数量，切换状态时保留同一组搜索结果。 */
export function filterTasks(
  tasks: readonly PublishTask[],
  query: string,
  filter: TaskFilter,
): { rows: PublishTask[]; counts: Record<TaskFilter, number> } {
  const text = query.trim().toLowerCase();
  const counts = { all: 0, unknown: 0, failed: 0, processing: 0, published: 0 };
  const rows: PublishTask[] = [];
  for (const task of tasks) {
    if (
      text &&
      ![
        task.title,
        task.sku,
        task.shopName,
        task.siteName,
        task.platformItemId,
        task.collectBoxId,
        task.remoteTaskId,
        task.message,
      ].some((value) => value?.toLowerCase().includes(text))
    )
      continue;
    const group = taskGroup(task.status);
    counts.all++;
    if (group !== "all") counts[group]++;
    if (filter === "all" || group === filter) rows.push(task);
  }
  return { rows, counts };
}

/** 采集箱编号仅代表建箱成功，不能据此判断是否已有发布回执。 */
export function canReleaseTask(task: PublishTask): boolean {
  return (
    task.canRelease === true &&
    task.status === "publish_unknown" &&
    task.route !== "synced" &&
    !task.remoteTaskId &&
    !task.remoteStatus &&
    !task.platformItemId
  );
}

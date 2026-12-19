import type { ProductStatus } from "@/types";

export const STATUS_LABELS: Record<ProductStatus, string> = {
  pending_config: "待配置",
  needs_fix: "需修正",
  created: "已创建",
  create_failed: "创建失败",
  create_unknown: "创建待核对",
  submitting: "正在提交",
  submitted: "已提交发布",
  processing: "发布处理中",
  published: "发布成功",
  publish_failed: "发布失败",
  publish_unknown: "发布待核对",
};

export const STATUS_GROUPS: { label: string; statuses: ProductStatus[] }[] = [
  { label: "准备", statuses: ["pending_config", "needs_fix"] },
  { label: "采集箱", statuses: ["created", "create_failed", "create_unknown"] },
  { label: "提交", statuses: ["submitting", "submitted"] },
  {
    label: "妙手处理",
    statuses: ["processing", "published", "publish_failed", "publish_unknown"],
  },
];

export type StatusTone = "attention" | "success" | "neutral";

const ATTENTION: ReadonlySet<ProductStatus> = new Set<ProductStatus>([
  "needs_fix",
  "create_failed",
  "create_unknown",
  "publish_failed",
  "publish_unknown",
]);

/** attention 表示需要人来处理。 */
export function getStatusTone(status: ProductStatus): StatusTone {
  if (ATTENTION.has(status)) return "attention";
  return status === "published" ? "success" : "neutral";
}

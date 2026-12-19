import { useProductStore } from "@/stores/products";
import type { ProductStatus } from "@/types";
import { STATUS_LABELS } from "@/utils/status";

/** 原版只有「待配置」。模板设好后再这样显示会误导，改称「待发布」。 */
export function useStatusLabel(): (status: ProductStatus) => string {
  const templateReady = useProductStore((state) => state.counts.templateReady);
  return (status) =>
    status === "pending_config" && templateReady ? "待发布" : STATUS_LABELS[status];
}

import { inspectMaterials } from "@/api/materials";
import type { ProductSummary } from "@/types";

import { messageOf } from "./errors";
import { canAcceptMaterials, imageChangeSummary } from "./materials";

type MaterialSource = Pick<ProductSummary, "id" | "folderName" | "sku">;

export interface MaterialRow extends MaterialSource {
  status: "same" | "changed" | "error";
  summary: string;
}

export interface MaterialReport {
  rows: MaterialRow[];
  issue: string;
}

/** 批量列表只留摘要。打开单款时再核对一次，不能用扫描时的凭据直接采纳。 */
export async function inspectMaterialRow({
  id,
  folderName,
  sku,
}: MaterialSource): Promise<MaterialRow> {
  const source = { id, folderName, sku };
  try {
    const result = await inspectMaterials(id);
    if (result.issues.length || (result.changed && !canAcceptMaterials(result))) {
      const more = result.issues.length > 1 ? ` 等 ${result.issues.length} 项` : "";
      const reason = result.issues[0] || "无法采纳，请查看详情";
      return { ...source, status: "error", summary: reason + more };
    }
    if (!result.changed) return { ...source, status: "same", summary: "无变化" };
    const summary = [
      result.legacy && "待建立比对记录",
      result.title !== result.nextTitle && "标题变更",
      imageChangeSummary(result.images),
    ]
      .filter(Boolean)
      .join(" · ");
    return { ...source, status: "changed", summary: summary || "待核对" };
  } catch (error) {
    return { ...source, status: "error", summary: messageOf(error) || "读取素材失败" };
  }
}

/** 每次只读一款，停止时保留已经发出的这一款，后续款不再读取。 */
export async function scanMaterials(
  batch: readonly MaterialSource[],
  signal: AbortSignal,
  check: () => string,
  onProgress: (done: number) => void,
): Promise<MaterialReport> {
  const rows: MaterialRow[] = [];
  for (const item of batch) {
    if (signal.aborted) break;
    const issue = check();
    if (issue) return { rows, issue };
    rows.push(await inspectMaterialRow(item));
    onProgress(rows.length);
  }
  return { rows, issue: check() };
}

export function groupMaterials(
  rows: MaterialRow[],
): Record<"all" | "changed" | "error", MaterialRow[]> {
  const changed = rows.filter((row) => row.status === "changed");
  const error = rows.filter((row) => row.status === "error");
  return {
    all: [...changed, ...error, ...rows.filter((row) => row.status === "same")],
    changed,
    error,
  };
}

/** 标题、状态改变后，本款可能离开筛选范围。其他商品始终按起始快照核对。 */
export function afterMaterialAcceptance<T extends { id: number }>(
  batch: readonly T[],
  id: number,
  visible: readonly T[],
  checked: ReadonlySet<number>,
): T[] {
  const current = visible.find((row) => row.id === id && checked.has(id));
  return batch.flatMap((row) => {
    if (row.id !== id) return [row];
    return current ? [current] : [];
  });
}

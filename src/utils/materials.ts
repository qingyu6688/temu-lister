import type { MaterialImage, MaterialReview, MaterialSize } from "@/types/materials";

export const IMAGE_CHANGES: Record<MaterialImage["kind"], string> = {
  added: "新增",
  replaced: "同名替换",
  removed: "移除",
  unknown: "待核实",
  unchanged: "未变",
};

/** 对比同名文件时尺寸和大小可能完全相同，变更类别以内容比对结果为准。 */
export function imageChangeSummary(images: readonly MaterialImage[]): string {
  const counts = new Map<MaterialImage["kind"], number>();
  for (const { kind } of images) counts.set(kind, (counts.get(kind) ?? 0) + 1);
  return (["added", "replaced", "removed", "unknown"] as const)
    .filter((kind) => counts.has(kind))
    .map((kind) => `${IMAGE_CHANGES[kind]} ${counts.get(kind)}`)
    .join(" · ");
}

export function describeMaterialSize(size: MaterialSize | null): string {
  if (!size) return "—";
  const { width, height, sizeBytes } = size;
  return `${width} × ${height} · ${sizeBytes.toLocaleString("zh-CN")} 字节`;
}

export function canAcceptMaterials(review: MaterialReview): boolean {
  return (
    review.canAccept &&
    review.changed &&
    !review.issues.length &&
    !!review.token &&
    (!review.manualTitle || review.nextTitle === review.title) &&
    review.images.some((image) => image.after !== null)
  );
}

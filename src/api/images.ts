import type { SharedImageConfig, SharedPlacement } from "@/types";

import { call } from "./client";

export type ImageKind = "product" | "shared";
export type ThumbSize = "small" | "large";

const thumbCache = new Map<string, Promise<string>>();

export function getThumb(kind: ImageKind, id: number, size: ThumbSize): Promise<string> {
  const key = `${kind}:${id}:${size}`;
  const cached = thumbCache.get(key);
  if (cached) return cached;
  const request = call<string>("images.thumb", { kind, id, size });
  thumbCache.set(key, request);
  // 失败的不缓存，文件恢复后能重新加载
  request.catch(() => {
    if (thumbCache.get(key) === request) thumbCache.delete(key);
  });
  return request;
}

/** 重新导入后原图可能换过，缓存要清掉。 */
export const clearThumbCache = () => thumbCache.clear();

export const getSharedImages = () => call<SharedImageConfig>("sharedImages.get");

export const loadSharedFolder = (path: string) =>
  call<SharedImageConfig>("sharedImages.loadFolder", { path });

export const configureSharedImages = (enabled: boolean, placement: SharedPlacement) =>
  call<SharedImageConfig>("sharedImages.configure", { enabled, placement });

export const reorderSharedImages = (imageIds: number[]) =>
  call<SharedImageConfig>("sharedImages.reorder", { imageIds });

export const removeSharedImages = (ids: number[]) =>
  call<SharedImageConfig>("sharedImages.remove", { ids });

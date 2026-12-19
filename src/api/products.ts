import type {
  CoverDefaults,
  ImportResult,
  PreviewItem,
  ProductCounts,
  ProductDetail,
  ProductFilter,
  ProductSummary,
} from "@/types";

import { call } from "./client";

export const importProducts = (path: string, titleCsv: string) =>
  call<ImportResult>("products.import", { path, titleCsv });

export const listProducts = (query: string, status: ProductFilter) =>
  call<ProductSummary[]>("products.list", { query, status });

export const getProductCounts = () => call<ProductCounts>("products.counts");

export const getProduct = (id: number) => call<ProductDetail>("products.get", { id });

export const updateProduct = (id: number, title: string, sku: string) =>
  call<ProductDetail>("products.update", { id, title, sku });

export const reorderProductImages = (id: number, imageIds: number[]) =>
  call<ProductDetail>("products.reorderImages", { id, imageIds });

export const deleteProducts = (ids: number[]) =>
  call<{ deleted: number }>("products.delete", { ids });

export const validateProducts = (ids: number[]) =>
  call<PreviewItem[]>("products.validate", { ids });

/** path 传空字符串时保存到数据目录的 exports。 */
export const exportPreview = (ids: number[], path: string) =>
  call<{ path: string }>("products.exportPreview", { ids, path });

export const getCoverDefaults = () => call<CoverDefaults>("products.coverDefaults");

export const saveCoverDefaults = (rule: CoverDefaults) =>
  call<CoverDefaults>("products.saveCoverDefaults", { ...rule });

export const applyCoverDefaults = (ids: number[], position: number) =>
  call<{ updated: number; skipped: string[] }>("products.applyCoverDefaults", { ids, position });

export const setProductCovers = (ids: number[], position: number) =>
  call<{ updated: number; skipped: string[] }>("products.setCovers", { ids, position });

export const openProductFolder = (id: number) => call<null>("products.openFolder", { id });

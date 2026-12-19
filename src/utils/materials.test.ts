import { expect, it } from "vitest";

import type { MaterialReview } from "@/types/materials";

import { canAcceptMaterials, describeMaterialSize, imageChangeSummary } from "./materials";

const size = { width: 960, height: 800, sizeBytes: 4352 };
const review: MaterialReview = {
  id: 7,
  folderName: "新款",
  sku: "SKU-01",
  title: "Old title",
  fileTitle: "New title",
  nextTitle: "New title",
  manualTitle: false,
  token: "review-7",
  legacy: false,
  protected: false,
  changed: true,
  canAccept: true,
  issues: [],
  images: [
    { name: "3.png", kind: "unchanged", before: size, after: size },
    { name: "1.png", kind: "replaced", before: size, after: size },
    { name: "2.png", kind: "unknown", before: size, after: size },
    { name: "5.png", kind: "added", before: null, after: size },
    { name: "6.png", kind: "added", before: null, after: size },
    { name: "4.png", kind: "removed", before: size, after: null },
  ],
  history: [],
};

it("同名替换遵从内容比对结果，摘要不改变手排顺序", () => {
  const before = structuredClone(review.images);
  expect(imageChangeSummary(review.images)).toBe("新增 2 · 同名替换 1 · 移除 1 · 待核实 1");
  expect(review.images).toEqual(before);
  expect(imageChangeSummary(review.images.slice(0, 1))).toBe("");
  expect(imageChangeSummary([])).toBe("");
});

it("尺寸和字节精确展示，缺少原记录或文件时显示占位", () => {
  expect(describeMaterialSize(size)).toBe("960 × 800 · 4,352 字节");
  expect(describeMaterialSize(null)).toBe("—");
});

it("旧库建档和已创建款也可以确认本机素材", () => {
  expect(canAcceptMaterials({ ...review, legacy: true, protected: true })).toBe(true);
});

it("手工编辑的标题不被文件标题替换", () => {
  expect(canAcceptMaterials({ ...review, manualTitle: true })).toBe(false);
  expect(canAcceptMaterials({ ...review, manualTitle: true, nextTitle: review.title })).toBe(true);
});

it.each([
  { canAccept: false },
  { changed: false },
  { token: "" },
  { issues: ["文件已损坏"] },
  { images: [] },
  { images: review.images.filter((image) => image.kind === "removed") },
])("不允许采纳异常、空白或未授权的核对结果 %#", (input) => {
  expect(canAcceptMaterials({ ...review, ...input })).toBe(false);
});

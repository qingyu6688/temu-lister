import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BatchResults } from "@/components/ui/BatchResults";
import type { PreviewItem, PublishPlanItem } from "@/types";

import { BATCH_PAGE_SIZE, batchPage, previewBatch, publishBatch } from "./batchPages";

function makeItem(id: number): PublishPlanItem {
  return {
    id,
    title: `商品 ${id}`,
    sku: String(id),
    folderName: String(id),
    imageCount: 3,
    coverImageId: id,
    issues: id % 2 === 0 ? ["缺少标题"] : [],
    route: "direct",
    blockers: id % 3 === 0 ? ["缺少库存"] : [],
  };
}
const ids = (items: readonly PreviewItem[]): number[] => items.map((item) => item.id);

describe("批量校验和确认发布的结果分页", () => {
  const items = Array.from({ length: 1003 }, (_, index) => makeItem(index + 1));

  it("分页组件只为当前页创建图片节点，保留整批计数和导航按钮", () => {
    const html = renderToStaticMarkup(
      createElement(BatchResults<PreviewItem>, {
        batch: previewBatch(items),
        problemLabel: "只看问题",
        children: (rows) =>
          rows.map((item) => createElement("img", { key: item.id, alt: item.title })),
      }),
    );
    expect(html.match(/<img /g)).toHaveLength(BATCH_PAGE_SIZE);
    expect(html).toContain("全部 1003");
    expect(html).toContain("只看问题 501");
    expect(html).toContain("上一页");
    expect(html).toContain("下一页");
  });

  it("千款预览每次最多渲染 25 款，所有页合起来没有重复或漏项", () => {
    const batch = previewBatch(items);
    const first = batchPage(batch, 1, false);
    expect(first).toMatchObject({ current: 1, pages: 41, total: 1003, first: 1, last: 25 });
    expect(first.rows).toHaveLength(25);
    expect(first.rows.every((item) => item.issues.length > 0)).toBe(true);
    const seen = Array.from(
      { length: first.pages },
      (_, i) => batchPage(batch, i + 1, false).rows,
    ).flat();
    expect(ids(seen).sort((a, b) => a - b)).toEqual(ids(items));
    expect(batchPage(batch, 41, false)).toMatchObject({ first: 1001, last: 1003 });
  });

  it("只看问题时页码不会越界，导出仍取全部原始商品且保持原顺序", () => {
    const batch = previewBatch(items);
    const page = batchPage(batch, 41, true);
    expect(page).toMatchObject({ current: 21, pages: 21, total: 501, first: 501, last: 501 });
    expect(ids(page.rows)).toEqual([1002]);
    expect(batch.exportIds).toEqual(ids(items));
  });

  it("只看跳过项或切换页码，不会把本次提交缩小到当前页或混入被跳过的商品", () => {
    const batch = publishBatch(items);
    const skipped = batchPage(batch, 2, true);
    expect(skipped.rows).toHaveLength(BATCH_PAGE_SIZE);
    expect(skipped.rows.every((item) => item.blockers.length > 0)).toBe(true);
    expect(skipped.total).toBe(334);
    expect(batch.readyIds).toEqual(ids(items.filter((item) => item.blockers.length === 0)));
    expect(batch.readyIds).toHaveLength(669);
  });

  it("采集箱警告仅由实际可提交的采集箱商品决定，与当前显示页无关", () => {
    const saved = { ...makeItem(1), route: "collect_box" as const };
    const blocked = { ...makeItem(3), route: "collect_box" as const };
    expect(publishBatch([blocked]).usesSavedContent).toBe(false);
    expect(publishBatch([blocked]).readyIds).toEqual([]);
    expect(publishBatch([...items, saved]).usesSavedContent).toBe(true);
  });

  it("空结果、整页与越界请求都有确定范围", () => {
    const empty = batchPage(previewBatch([]), 0, false);
    expect(empty).toMatchObject({ current: 1, pages: 1, first: 0, last: 0, total: 0, rows: [] });
    const single = batchPage(previewBatch(items.slice(0, BATCH_PAGE_SIZE)), 2, false);
    expect(single).toMatchObject({ current: 1, pages: 1, first: 1, last: 25, total: 25 });
  });
});

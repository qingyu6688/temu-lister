import type { PreviewItem, PublishPlanItem } from "@/types";

export const BATCH_PAGE_SIZE = 25;

export interface BatchRows<T> {
  all: T[];
  problems: T[];
}

/** 只对展示顺序做调整。导出仍使用原始报告的全部编号，发布只取计划里允许提交的编号。 */
export function previewBatch(report: readonly PreviewItem[]): BatchRows<PreviewItem> & {
  exportIds: number[];
} {
  const problems = report.filter((item) => item.issues.length > 0);
  return {
    all: [...problems, ...report.filter((item) => item.issues.length === 0)],
    problems,
    exportIds: report.map((item) => item.id),
  };
}

export function publishBatch(items: readonly PublishPlanItem[]): BatchRows<PublishPlanItem> & {
  readyIds: number[];
  usesSavedContent: boolean;
} {
  const problems = items.filter((item) => item.blockers.length > 0);
  const ready = items.filter((item) => item.blockers.length === 0);
  return {
    all: [...problems, ...ready],
    problems,
    readyIds: ready.map((item) => item.id),
    usesSavedContent: ready.some((item) => item.route === "collect_box"),
  };
}

export function batchPage<T>(
  batch: BatchRows<T>,
  page: number,
  onlyProblems: boolean,
): {
  rows: T[];
  current: number;
  pages: number;
  total: number;
  first: number;
  last: number;
} {
  const items = onlyProblems ? batch.problems : batch.all;
  const total = items.length;
  const pages = Math.max(1, Math.ceil(total / BATCH_PAGE_SIZE));
  const current = Math.max(1, Math.min(page, pages));
  const start = (current - 1) * BATCH_PAGE_SIZE;
  const last = Math.min(total, start + BATCH_PAGE_SIZE);
  return {
    rows: items.slice(start, last),
    current,
    pages,
    total,
    first: total === 0 ? 0 : start + 1,
    last,
  };
}

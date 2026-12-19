import { useRef, useState, type ReactNode } from "react";

import { batchPage, type BatchRows } from "@/utils/batchPages";
import { cn } from "@/utils/cn";

import { Button } from "./Button";

interface BatchResultsProps<T> {
  batch: BatchRows<T>;
  problemLabel: string;
  summary?: ReactNode;
  children: (rows: readonly T[]) => ReactNode;
}

/** 分页和筛选只负责展示。弹窗的导出或发布范围始终由完整报告决定。 */
export function BatchResults<T>({ batch, problemLabel, summary, children }: BatchResultsProps<T>) {
  const top = useRef<HTMLDivElement>(null);
  const [page, setPage] = useState(1);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const { rows, current, pages, total, first, last } = batchPage(batch, page, onlyProblems);

  const show = (nextPage: number, problems = onlyProblems): void => {
    setOnlyProblems(problems);
    setPage(nextPage);
    top.current?.scrollIntoView({ block: "start" });
  };

  return (
    <div ref={top}>
      <div className="sticky top-0 z-10 border-b border-line bg-white">
        {summary}
        <div className="flex items-center gap-2 py-2">
          <div role="group" aria-label="显示范围" className="flex gap-1">
            {[false, true].map((problems) => (
              <Button
                key={String(problems)}
                variant="ghost"
                disabled={problems && batch.problems.length === 0}
                aria-pressed={onlyProblems === problems}
                className={cn(
                  "h-7 px-2.5",
                  onlyProblems === problems && "bg-accent-soft text-accent",
                )}
                onClick={() => show(1, problems)}
              >
                {problems ? `${problemLabel} ${batch.problems.length}` : `全部 ${batch.all.length}`}
              </Button>
            ))}
          </div>
          <span aria-live="polite" className="ml-auto text-xs text-muted">
            {first}–{last} 款，共 {total} 款
          </span>
          {pages > 1 && (
            <>
              <Button
                className="h-7 px-2.5"
                disabled={current === 1}
                onClick={() => show(current - 1)}
              >
                上一页
              </Button>
              <span className="text-xs text-body">
                第 {current} / {pages} 页
              </span>
              <Button
                className="h-7 px-2.5"
                disabled={current === pages}
                onClick={() => show(current + 1)}
              >
                下一页
              </Button>
            </>
          )}
        </div>
      </div>
      {children(rows)}
    </div>
  );
}

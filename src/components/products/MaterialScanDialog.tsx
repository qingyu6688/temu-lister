import { useEffect, useRef, useState, type ReactElement } from "react";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { getBatchIssue, useProductStore } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError } from "@/stores/toast";
import type { ProductSummary } from "@/types";
import { batchPage } from "@/utils/batchPages";
import { cn } from "@/utils/cn";
import { messageOf } from "@/utils/errors";
import {
  afterMaterialAcceptance,
  groupMaterials,
  inspectMaterialRow,
  scanMaterials,
  type MaterialReport,
  type MaterialRow,
} from "@/utils/materialScan";

import { MaterialDialog } from "./MaterialDialog";

interface MaterialScanProps {
  batch: ProductSummary[];
  onClose: () => void;
}

function scopeIssue(batch: ProductSummary[]): string {
  const { queue, queueError, syncing } = usePublishStore.getState();
  if (queueError || queue?.running || syncing) return "请先确认发布和回查均已结束。";
  return getBatchIssue(batch)?.message ?? "";
}

/** 批次可含上千款。两次读取之间状态没变时，避免逐款重新比较整批。 */
function scanGuard(batch: ProductSummary[]): () => string {
  let products: ReturnType<typeof useProductStore.getState> | undefined;
  let publish: ReturnType<typeof usePublishStore.getState> | undefined;
  return () => {
    const nextProducts = useProductStore.getState();
    const nextPublish = usePublishStore.getState();
    if (products === nextProducts && publish === nextPublish) return "";
    products = nextProducts;
    publish = nextPublish;
    return scopeIssue(batch);
  };
}

export function MaterialScanDialog({ batch, onClose }: MaterialScanProps): ReactElement {
  const controller = useRef<AbortController | null>(null);
  const [stopping, setStopping] = useState(false);
  const [done, setDone] = useState(0);
  const [report, setReport] = useState<MaterialReport | null>(null);

  useEffect(() => {
    const task = new AbortController();
    controller.current = task;
    const run = async (): Promise<void> => {
      try {
        const result = await scanMaterials(batch, task.signal, scanGuard(batch), (count) => {
          if (controller.current === task) setDone(count);
        });
        if (controller.current === task) setReport(result);
      } catch (error) {
        if (controller.current === task) setReport({ rows: [], issue: messageOf(error) });
      }
    };
    // 等本次挂载稳定后再发出首个请求，避免严格模式下重复读取第一款。
    queueMicrotask(() => {
      if (!task.signal.aborted) void run();
    });
    return () => {
      controller.current = null;
      task.abort();
    };
  }, [batch]);

  const stop = (): void => {
    controller.current?.abort();
    setStopping(true);
  };

  if (report) return <ScanResults batch={batch} report={report} onClose={onClose} />;
  return (
    <Dialog
      open
      title="批量核对素材"
      onClose={stop}
      footer={
        <Button onClick={stop} disabled={stopping}>
          {stopping ? "正在停止" : "停止核对"}
        </Button>
      }
    >
      <p role="status" className="flex justify-between">
        {stopping ? "正在等待当前款读取完成" : "正在比对本机图片和标题"}
        <span className="font-semibold text-accent">
          {done} / {batch.length} 款
        </span>
      </p>
      <progress
        className="my-3 h-2 w-full accent-accent"
        aria-label="素材核对进度"
        value={done}
        max={batch.length}
      />
      <p className="text-muted">停止后可查看已核对的款式。核对过程不会修改商品。</p>
    </Dialog>
  );
}

const FILTERS = { all: "全部", changed: "待核对", error: "异常" };
type ScanFilter = keyof typeof FILTERS;

function ScanResults({
  batch,
  report,
  onClose,
}: MaterialScanProps & { report: MaterialReport }): ReactElement {
  const [expected, setExpected] = useState(batch);
  const [rows, setRows] = useState(report.rows);
  const [selected, setSelected] = useState<MaterialRow | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [saved, setSaved] = useState("");
  const [filter, setFilter] = useState<ScanFilter>("all");
  const [page, setPage] = useState(1);
  const top = useRef<HTMLDivElement>(null);

  const accepted = async (item: MaterialRow): Promise<void> => {
    setSelected(null);
    setRefreshing(true);
    try {
      await useProductStore.getState().refreshMaterials();
      const { items, checked, loading, loadError } = useProductStore.getState();
      if (loading || loadError) throw new Error(loadError || "列表还在刷新，请稍后再试。");
      setExpected((previous) => afterMaterialAcceptance(previous, item.id, items, checked));
      const updated = await inspectMaterialRow(item);
      setRows((previous) => previous.map((row) => (row.id === item.id ? updated : row)));
      setSaved(`已更新「${item.folderName}」的本机素材记录`);
    } catch (error) {
      showError(`已采纳，但刷新失败。请重新核对。\n${messageOf(error)}`);
    } finally {
      setRefreshing(false);
    }
  };

  if (selected) {
    return (
      <MaterialDialog
        id={selected.id}
        onCheck={() => scopeIssue(expected)}
        onClose={() => setSelected(null)}
        onAccepted={() => void accepted(selected)}
      />
    );
  }

  const open = (item: MaterialRow): void => {
    const issue = scopeIssue(expected);
    if (issue) return showError(issue);
    setSaved("");
    setSelected(item);
  };
  const show = (number: number, next = filter): void => {
    setFilter(next);
    setPage(number);
    top.current?.scrollIntoView({ block: "start" });
  };
  const remaining = batch.length - rows.length;
  const groups = groupMaterials(rows);
  const result = batchPage({ all: groups[filter], problems: [] }, page, false);

  return (
    <Dialog
      open
      title="批量核对素材"
      description={
        remaining
          ? `已停止，已核对 ${rows.length} 款，剩余 ${remaining} 款未读取。`
          : `已核对 ${rows.length} 款。打开单款详情，确认后才会更新本机记录。`
      }
      onClose={() => !refreshing && onClose()}
      className="w-[800px]"
      footer={
        <>
          <span
            role="status"
            title={saved}
            className={cn(
              "mr-auto truncate self-center",
              refreshing ? "text-muted" : "text-success",
            )}
          >
            {refreshing ? "正在刷新本机记录…" : saved}
          </span>
          <Button disabled={refreshing} onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      {report.issue && (
        <p role="alert" className="mb-2 text-danger">
          {report.issue}
        </p>
      )}
      <div ref={top}>
        <ResultNavigation
          groups={groups}
          filter={filter}
          current={result.current}
          pages={result.pages}
          onShow={show}
        />
        {!result.total && (
          <p role="status" className="py-8 text-center text-muted">
            {filter === "all"
              ? "尚无核对结果"
              : filter === "changed"
                ? "没有待核对的款式"
                : "没有异常款式"}
          </p>
        )}
        <ul className="divide-y divide-line">
          {result.rows.map((item) => (
            <MaterialResult
              key={item.id}
              item={item}
              disabled={refreshing || !!report.issue}
              inScope={expected.some(({ id }) => id === item.id)}
              onOpen={() => open(item)}
            />
          ))}
        </ul>
      </div>
    </Dialog>
  );
}

interface ResultNavigationProps {
  groups: ReturnType<typeof groupMaterials>;
  filter: ScanFilter;
  current: number;
  pages: number;
  onShow: (page: number, filter?: ScanFilter) => void;
}

function ResultNavigation({
  groups,
  filter,
  current,
  pages,
  onShow,
}: ResultNavigationProps): ReactElement {
  return (
    <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-white py-2">
      <div role="group" aria-label="核对结果" className="mr-auto flex gap-1">
        {(Object.keys(FILTERS) as ScanFilter[]).map((key) => (
          <Button
            key={key}
            variant="ghost"
            aria-pressed={filter === key}
            className={cn("h-7 px-2.5", filter === key && "bg-accent-soft text-accent")}
            onClick={() => onShow(1, key)}
          >
            {FILTERS[key]} {groups[key].length}
          </Button>
        ))}
      </div>
      {pages > 1 && (
        <>
          <Button
            className="h-7 px-2.5"
            disabled={current === 1}
            onClick={() => onShow(current - 1)}
          >
            上一页
          </Button>
          <span aria-live="polite" className="text-xs">
            第 {current} / {pages} 页
          </span>
          <Button
            className="h-7 px-2.5"
            disabled={current === pages}
            onClick={() => onShow(current + 1)}
          >
            下一页
          </Button>
        </>
      )}
    </div>
  );
}

interface MaterialResultProps {
  item: MaterialRow;
  disabled: boolean;
  inScope: boolean;
  onOpen: () => void;
}

const ROW_COLORS = { same: "text-muted", changed: "text-attention", error: "text-danger" };

function MaterialResult({ item, disabled, inScope, onOpen }: MaterialResultProps): ReactElement {
  return (
    <li className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_auto] items-center gap-4 py-2.5">
      <div data-selectable>
        <p className="truncate font-medium text-ink" title={item.folderName}>
          {item.folderName}
        </p>
        <p className="truncate text-xs text-muted" title={item.sku}>
          {item.sku}
        </p>
      </div>
      <p
        data-selectable
        className={cn("line-clamp-2 break-all", ROW_COLORS[item.status])}
        title={item.summary}
      >
        {item.summary}
      </p>
      {inScope ? (
        <Button disabled={disabled} onClick={onOpen} aria-label={`核对 ${item.folderName} 的素材`}>
          {item.status === "changed" ? "核对变化" : "查看详情"}
        </Button>
      ) : (
        <span className="text-xs text-muted">已移出筛选范围</span>
      )}
    </li>
  );
}

import {
  ArrowsClockwiseIcon,
  DownloadSimpleIcon,
  ListChecksIcon,
  StackIcon,
  XIcon,
} from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { clearThumbCache } from "@/api/images";
import { exportPublishBatch, getPublishBatch, listPublishBatches } from "@/api/publish";
import { canPickFiles, pickSavePath } from "@/api/system";
import { BatchProgress } from "@/components/products/BatchProgress";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Select } from "@/components/ui/Field";
import { useBatchCheck } from "@/hooks/useBatchCheck";
import { useProductStore } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError } from "@/stores/toast";
import type { PublishPlan } from "@/types";
import type { PublishBatchDetail, PublishBatchSummary } from "@/types/publishBatch";
import { cn } from "@/utils/cn";
import { messageOf } from "@/utils/errors";
import { BATCH_STATES, checkResume } from "@/utils/publishBatch";

import { PublishBatchRows } from "./PublishBatchRows";
import { PublishDialog } from "./PublishDialog";

interface BatchSelection {
  selected: number;
  onSelect: (id: number) => void;
}

interface BatchRead {
  selected: number;
  revision: number;
  attempt: number;
  list: PublishBatchSummary[];
  detail: PublishBatchDetail | null;
  error: string;
}

function useBatchRecords(selected: number) {
  const revision = usePublishStore((state) => state.revision);
  const [attempt, setAttempt] = useState(0);
  const [read, setRead] = useState<BatchRead | null>(null);
  useEffect(() => {
    let current = true;
    const request = { selected, revision, attempt };
    const load = async (): Promise<void> => {
      let list: PublishBatchSummary[] = [];
      try {
        list = await listPublishBatches();
        if (!current) return;
        const id = selected || list[0]?.id;
        if (id && !list.some((batch) => batch.id === id)) {
          throw new Error("找不到这条发布批次，请选择其他批次。");
        }
        const detail = id ? await getPublishBatch(id) : null;
        if (detail && detail.id !== id) throw new Error("批次编号不符，请刷新后重试。");
        if (current) setRead({ ...request, list, detail, error: "" });
      } catch (error) {
        if (current) setRead({ ...request, list, detail: null, error: messageOf(error) });
      }
    };
    void load();
    return () => {
      current = false;
    };
  }, [selected, revision, attempt]);
  // 切换批次立即隐藏旧明细，同一批队列推进时保留当前阅读位置。
  const loading =
    read?.selected !== selected || read.revision !== revision || read.attempt !== attempt;
  const detail = read?.selected === selected ? read.detail : null;
  return {
    detail,
    loading,
    list: read?.list ?? [],
    error: loading ? "" : read?.error,
    refresh: (): void => setAttempt((value) => value + 1),
  };
}

function batchLabel(row: PublishBatchSummary): string {
  const state = row.state === "completed" && row.pending ? "本轮已结束" : BATCH_STATES[row.state];
  return `#${row.id}  /  ${row.createdAt.replace("T", " ")}  /  ${row.shopName} · ${row.siteName}  /  ${state} · 未开始 ${row.pending} 款`;
}

export function PublishBatches({ selected, onSelect }: BatchSelection) {
  const { detail, list, loading, error, refresh } = useBatchRecords(selected);
  const [saved, setSaved] = useState<{ id: number; path: string } | null>(null);
  return (
    <section aria-label="发布批次">
      <div className="flex items-center gap-2">
        {list.length > 0 && (
          <Select
            aria-label="选择发布批次"
            value={selected || list[0].id}
            onChange={(event) => onSelect(Number(event.target.value))}
            className="min-w-0 max-w-[660px] flex-1 truncate"
          >
            {selected > 0 && !list.some(({ id }) => id === selected) && (
              <option value={selected} disabled>
                批次 #{selected} 不存在
              </option>
            )}
            {list.map((row) => (
              <option key={row.id} value={row.id}>
                {batchLabel(row)}
              </option>
            ))}
          </Select>
        )}
        <Button disabled={loading} onClick={refresh}>
          <ArrowsClockwiseIcon size={15} className={cn(loading && "animate-spin")} />
          刷新本机记录
        </Button>
        {detail && (
          <ExportBatch batchId={detail.id} onSaved={(path) => setSaved({ id: detail.id, path })} />
        )}
      </div>
      {saved && saved.id === detail?.id && (
        <div className="mt-2 flex items-center gap-2 text-xs text-success" role="status">
          <span data-selectable className="truncate" title={saved.path}>
            批次 #{saved.id} 已导出到 {saved.path}
          </span>
          <button
            type="button"
            aria-label="关闭导出提示"
            onClick={() => setSaved(null)}
            className="rounded p-1 hover:bg-canvas"
          >
            <XIcon size={14} />
          </button>
        </div>
      )}
      {error ? (
        <p className="py-6 text-danger" role="alert">
          {error}
        </p>
      ) : detail ? (
        <BatchReview key={detail.id} batch={detail} loading={loading} />
      ) : loading ? (
        <p role="status" className="py-8 text-center text-muted">
          正在读取发布批次…
        </p>
      ) : (
        <div className="mx-auto max-w-md py-14 text-center">
          <StackIcon className="mx-auto mb-3 text-muted" size={34} />
          <h2 className="text-base font-semibold text-ink">还没有发布批次</h2>
          <p className="mt-2 leading-6 text-muted">
            确认发布并启动队列后，这里会记录每一款的提交结果。队列中断后，可重新核对未开始款。旧版本的记录仍在「发布任务」中。
          </p>
        </div>
      )}
    </section>
  );
}

function ExportBatch({ batchId, onSaved }: { batchId: number; onSaved: (path: string) => void }) {
  const [busy, setBusy] = useState(false);
  const save = async (): Promise<void> => {
    setBusy(true);
    try {
      const path = canPickFiles ? await pickSavePath(`发布批次-${batchId}.csv`, "csv") : "";
      if (path === null) return;
      const file = await exportPublishBatch(batchId, path);
      onSaved(file.path);
    } catch (error) {
      showError(error);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button className="ml-auto" disabled={busy} onClick={() => void save()}>
      <DownloadSimpleIcon size={15} />
      {busy ? "正在导出" : "导出整批 CSV"}
    </Button>
  );
}

function BatchReview({ batch, loading }: { batch: PublishBatchDetail; loading: boolean }) {
  const navigate = useNavigate();
  const [plan, setPlan] = useState<PublishPlan | null>(null);
  const { progress, run, cancel } = useBatchCheck();
  const { queue, queueError, syncing } = usePublishStore();
  const locked =
    loading || !!queue?.running || !!queueError || syncing || batch.state === "running";

  const locate = (id: number): void => {
    setPlan(null);
    const products = useProductStore.getState();
    if ((products.status || products.query) && !products.items.some((item) => item.id === id)) {
      products.setFilter({ query: "", status: "" });
    }
    void navigate(`/?product=${id}`);
  };

  const review = async (): Promise<void> => {
    if (locked || progress || plan) return;
    try {
      const ids = checkResume(batch, useProductStore.getState());
      const result = await run("plan", ids, "", batch.id);
      if (!result) return;
      checkResume(batch, useProductStore.getState(), result);
      clearThumbCache();
      setPlan(result);
    } catch (error) {
      showError(error);
    }
  };

  const confirm = (): boolean => {
    if (!plan) return false;
    try {
      if (locked) throw new Error("请等待队列结束并刷新本机记录，再核对未开始款。");
      checkResume(batch, useProductStore.getState(), plan);
      return true;
    } catch (error) {
      setPlan(null);
      showError(error);
      return false;
    }
  };

  return (
    <>
      <PublishBatchRows batch={batch} onLocate={locate}>
        {batch.pending > 0 && batch.state !== "running" && (
          <Button
            variant="primary"
            disabled={locked || !batch.resumable || !!progress}
            onClick={() => void review()}
          >
            <ListChecksIcon size={16} />
            核对未开始款 · {batch.resumable}
          </Button>
        )}
      </PublishBatchRows>
      {progress && (
        <Dialog open title={`核对批次 #${batch.id} 的未开始款`} onClose={cancel} footer={null}>
          <BatchProgress resuming progress={progress} onCancel={cancel} />
        </Dialog>
      )}
      {plan && (
        <PublishDialog
          plan={plan}
          onClose={() => setPlan(null)}
          onLocate={locate}
          onCheck={confirm}
        />
      )}
    </>
  );
}

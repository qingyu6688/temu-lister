import { CircleNotchIcon, MagnifyingGlassPlusIcon } from "@phosphor-icons/react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router";

import { getTitleCover } from "@/api/titleJobs";
import { Thumb } from "@/components/Thumb";
import { BatchResults } from "@/components/ui/BatchResults";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { useTitleJob } from "@/hooks/useTitleJob";
import { getBatchIssue, useProductStore, type BatchItem } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import type { TitleCandidate, TitlePlan } from "@/types/titleJobs";
import { messageOf } from "@/utils/errors";

import { TitleReview } from "./TitleReview";

interface TitleProps {
  plan: TitlePlan;
  batch: BatchItem[];
  ids: number[];
  onClose: () => void;
}

export function TitleDialog({ plan, batch, ids, onClose }: TitleProps) {
  const navigate = useNavigate();
  const [issue, setIssue] = useState("");
  const { started, running, job, error, start, cancel, cancelling, refresh } = useTitleJob(
    plan.planId,
    ids,
  );

  const check = (saved: number[] = []): string => {
    const { queue, queueError, syncing } = usePublishStore.getState();
    if (queue?.running || queueError || syncing) return "请等发布或回查结束后重新核对商品。";
    // 部分写入后，已补齐标题的商品可能不再满足当前筛选条件。
    const { items, checked } = useProductStore.getState();
    const savedIds = new Set(saved);
    const expected = batch.filter((row) => !savedIds.has(row.id));
    expected.push(...items.filter((row) => savedIds.has(row.id) && checked.has(row.id)));
    return getBatchIssue(expected)?.message ?? "";
  };

  if (!started) {
    const confirm = (): void => {
      const reason = check();
      if (reason) return setIssue(reason);
      void start();
    };
    const configure = (): void => {
      onClose();
      void navigate("/connection?tab=titles");
    };
    return (
      <Dialog
        open
        onClose={onClose}
        title="AI 补标题"
        description={
          plan.ready
            ? `已选 ${batch.length} 款，待生成 ${ids.length} 款，跳过 ${batch.length - ids.length} 款。仅补缺失的英文标题。`
            : "请先在连接设置里选择支持图片输入的模型。当前没有发送图片。"
        }
        className="w-[800px]"
        footer={
          <>
            {ids.length > 0 && (
              <p className="mr-auto self-center text-attention">
                最多请求 {ids.length} 次，服务可能收费。
              </p>
            )}
            <Button variant="ghost" onClick={onClose}>
              返回
            </Button>
            {!plan.ready ? (
              <Button variant="primary" onClick={configure}>
                设置 AI 英文标题
              </Button>
            ) : ids.length > 0 ? (
              <Button variant="primary" disabled={!!issue} onClick={confirm}>
                确认生成 {ids.length} 款
              </Button>
            ) : null}
          </>
        }
      >
        {issue && (
          <p role="alert" className="mb-2 text-danger">
            {issue}
          </p>
        )}
        {plan.ready ? (
          <PlanRows plan={plan} />
        ) : (
          <p className="rounded-lg bg-sunken p-4 leading-6">
            服务配置独立于妙手。保存后回到商品页重新点「AI
            补标题」，核对首图和请求数，再决定是否生成。
          </p>
        )}
      </Dialog>
    );
  }

  if (job && !running) {
    return <TitleReview job={job} plan={plan} onCheck={check} onClose={onClose} />;
  }

  const done = job?.done ?? 0;
  const canCancel = running && !cancelling;
  return (
    <Dialog
      open
      title={error ? "生成状态待核对" : cancelling ? "正在停止生成" : "正在生成英文标题"}
      onClose={error || !running ? onClose : cancel}
      footer={
        <>
          {error && (
            <Button variant="ghost" onClick={onClose}>
              关闭
            </Button>
          )}
          {error && job && <Button onClick={refresh}>刷新进度</Button>}
          {running && (
            <Button disabled={!canCancel} onClick={cancel}>
              {canCancel ? "停止生成" : "等待当前款返回"}
            </Button>
          )}
        </>
      }
    >
      {error ? (
        <p className="break-words text-danger" role="alert">
          {error}
        </p>
      ) : (
        <>
          <p role="status" className="flex items-center gap-2 text-ink">
            <CircleNotchIcon size={16} className="animate-spin text-accent" />
            已处理 {done} / {ids.length} 款
          </p>
          <progress
            className="my-3 h-2 w-full accent-accent"
            aria-label="标题生成进度"
            value={done}
            max={ids.length}
          />
        </>
      )}
      {running && (
        <p className="text-muted">停止后可审核已有建议。已发送的请求仍可能计费，请勿重复生成。</p>
      )}
    </Dialog>
  );
}

interface CoverPreview {
  row: TitleCandidate;
  url: string;
  error: string;
}

function PlanRows({ plan }: { plan: TitlePlan }) {
  const [preview, setPreview] = useState<CoverPreview | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const openCover = async (row: TitleCandidate, source: HTMLButtonElement): Promise<void> => {
    trigger.current = source;
    const request = { row, url: "", error: "" };
    setPreview(request);
    // 关闭再打开同一款也会创建新请求，不能让旧图覆盖它。
    try {
      const url = await getTitleCover(plan.planId, row.id);
      setPreview((current) => (current === request ? { ...request, url } : current));
    } catch (cause) {
      setPreview((current) =>
        current === request ? { ...request, error: messageOf(cause) } : current,
      );
    }
  };
  const closeCover = (): void => {
    setPreview(null);
    const button = trigger.current;
    requestAnimationFrame(() => button?.focus({ preventScroll: true }));
  };
  const send = plan.items.filter((row) => !row.reason);
  const skipped = plan.items.filter((row) => row.reason);
  return (
    <>
      <div className="rounded-lg bg-sunken px-4 py-3 leading-5">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 break-all text-ink">
            <p className="font-semibold">{plan.model}</p>
            <p className="text-muted" data-selectable>
              {plan.baseUrl}
            </p>
          </div>
          <p className="shrink-0 text-muted">
            每批最多 {plan.batchLimit} 款 · 每款最多 {plan.maxLength} 字符
          </p>
        </div>
        {send.length > 0 && (
          <p className="mt-2 border-t border-line pt-2">
            确认后仅向上方服务发送提示词和去除元数据的首图缩略图。每款最多一次，不自动重试。生成后先审核，再选择写入。
          </p>
        )}
        {send.length === plan.batchLimit && skipped.length > 0 && (
          <p className="mt-1 text-attention">已达本批上限。写入后可再次核对剩余款式。</p>
        )}
      </div>
      <BatchResults
        batch={{ all: [...send, ...skipped], problems: skipped }}
        problemLabel="只看跳过"
      >
        {(rows) => (
          <ul className="divide-y divide-line">
            {rows.map((row) => (
              <li key={row.id} className="grid grid-cols-2 items-center gap-3 py-2">
                {row.reason ? (
                  <>
                    <span className="flex items-center gap-3 break-all text-ink">
                      <Thumb
                        kind="product"
                        id={row.coverImageId}
                        alt=""
                        className="size-11 rounded-md [&_img]:object-contain"
                      />
                      {row.folderName}
                    </span>
                    <span className="break-words text-muted">跳过 · {row.reason}</span>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      aria-label={`放大查看 ${row.folderName} 首图`}
                      aria-haspopup="dialog"
                      title="放大查看即将发送的首图"
                      className="flex items-center gap-3 rounded-md text-left break-all text-ink hover:text-accent"
                      onClick={(event) => void openCover(row, event.currentTarget)}
                    >
                      <Thumb
                        kind="product"
                        id={row.coverImageId}
                        alt=""
                        className="size-11 rounded-md [&_img]:object-contain"
                      />
                      {row.folderName}
                      <MagnifyingGlassPlusIcon className="shrink-0 text-accent" size={16} />
                    </button>
                    <span className="font-medium text-accent">将发送首图</span>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </BatchResults>
      {preview && (
        <Dialog
          open
          onClose={closeCover}
          title="核对即将发送的首图"
          description="JPEG 缩略图，长边最多 768 像素。预览仅在本机处理，不联网。"
          className="w-[820px]"
          footer={<Button onClick={closeCover}>返回核对</Button>}
        >
          <p className="mb-2 truncate text-ink" title={preview.row.folderName}>
            {preview.row.folderName}
          </p>
          <div className="grid h-[min(768px,calc(84vh-188px))] place-items-center rounded-lg bg-sunken">
            {preview.error ? (
              <p role="alert" className="break-words px-5 text-danger">
                {preview.error}
              </p>
            ) : preview.url ? (
              <img
                className="h-[min(768px,calc(84vh-188px))] w-full object-contain"
                src={preview.url}
                alt={preview.row.folderName + " 即将发送的完整首图"}
                onError={() =>
                  setPreview((current) =>
                    current === preview
                      ? { ...preview, error: "无法显示首图，请返回并重新核对。" }
                      : current,
                  )
                }
              />
            ) : (
              <p role="status">正在读取本机首图…</p>
            )}
          </div>
        </Dialog>
      )}
    </>
  );
}

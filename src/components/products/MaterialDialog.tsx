import {
  ArrowClockwiseIcon,
  CircleNotchIcon,
  ClockCounterClockwiseIcon,
  MagnifyingGlassPlusIcon,
} from "@phosphor-icons/react";
import { useEffect, useRef, useState, type ReactElement } from "react";

import { acceptMaterials, getMaterialThumbnail, inspectMaterials } from "@/api/materials";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { useProductStore } from "@/stores/products";
import type { MaterialImage, MaterialReview } from "@/types/materials";
import { messageOf } from "@/utils/errors";
import {
  canAcceptMaterials,
  describeMaterialSize,
  IMAGE_CHANGES,
  imageChangeSummary,
} from "@/utils/materials";

interface MaterialDialogProps {
  id: number;
  onClose: () => void;
  onAccepted: () => void;
  onCheck?: () => string;
}

function editingIssue(id: number): string {
  const { drafts, savingIds, reorderingIds } = useProductStore.getState();
  if (savingIds.includes(id) || reorderingIds.includes(id)) {
    return "本款正在保存，请稍后重新核对。";
  }
  if (drafts[id]) return "本款有未保存的修改，请先返回保存或还原。";
  return "";
}

export function MaterialDialog(props: MaterialDialogProps): ReactElement {
  return <MaterialInspection key={props.id} {...props} />;
}

function useMaterialReview({ id, onClose, onAccepted, onCheck }: MaterialDialogProps) {
  const [review, setReview] = useState<MaterialReview | null>(null);
  const [round, setRound] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const writing = useRef(false);

  useEffect(() => {
    let current = true;
    const load = async (): Promise<void> => {
      try {
        const issue = editingIssue(id);
        if (issue) throw new Error(issue);
        const result = await inspectMaterials(id);
        if (current) setReview(result);
      } catch (cause) {
        if (current) setError(messageOf(cause));
      }
    };
    void load();
    return () => {
      current = false;
    };
  }, [id, round]);

  const refresh = (): void => {
    setReview(null);
    setError("");
    setRound((n) => n + 1);
  };
  const accept = async (): Promise<void> => {
    if (writing.current || error || !review || !canAcceptMaterials(review)) return;
    const reason = editingIssue(id) || onCheck?.();
    if (reason) return setError(reason);
    writing.current = true;
    setBusy(true);
    try {
      await acceptMaterials(id, review.token);
    } catch (cause) {
      writing.current = false;
      setBusy(false);
      setError(messageOf(cause));
      return;
    }
    onAccepted();
  };
  const close = (): void => {
    if (!writing.current) onClose();
  };

  return { review, error, busy, refresh, accept, close };
}

function MaterialInspection(props: MaterialDialogProps): ReactElement {
  const { review, error, busy, refresh, accept, close } = useMaterialReview(props);
  const loading = !review && !error;
  return (
    <Dialog
      open
      title="核对素材"
      onClose={close}
      className="w-[880px]"
      footer={
        <>
          <span className="mr-auto self-center text-muted">
            仅更新本机商品记录，不改源文件，不发布。
          </span>
          <Button variant="ghost" disabled={busy} onClick={close}>
            返回
          </Button>
          <Button onClick={refresh} disabled={busy || loading}>
            <ArrowClockwiseIcon size={15} />
            重新核对
          </Button>
          {review?.changed && (
            <Button
              variant="primary"
              disabled={busy || !!error || !canAcceptMaterials(review)}
              onClick={() => void accept()}
            >
              {busy ? "正在复核并保存" : review.legacy ? "确认当前素材" : "采纳新版本"}
            </Button>
          )}
        </>
      }
    >
      {loading ? (
        <p className="flex items-center gap-2 py-6" role="status">
          <CircleNotchIcon className="animate-spin text-accent" size={17} />
          正在核对本款标题和图片…
        </p>
      ) : error ? (
        <p role="alert" className="break-all rounded-lg bg-attention-soft px-3 py-2 text-danger">
          {error}
        </p>
      ) : review ? (
        <MaterialChanges review={review} />
      ) : null}
    </Dialog>
  );
}

function MaterialHistoryPanel({ review }: { review: MaterialReview }): ReactElement {
  const [historyOpen, setHistoryOpen] = useState(false);
  const { history } = review;
  return (
    <>
      <div className="flex items-center gap-3 border-y border-line py-1.5">
        <h2 className="min-w-0 truncate font-semibold text-ink" title={review.folderName}>
          {review.folderName}
        </h2>
        <span
          data-selectable
          className="max-w-[40%] shrink-0 truncate text-muted"
          title={review.sku}
        >
          货号 {review.sku}
        </span>
        <Button
          variant="ghost"
          className="ml-auto h-7 px-2 text-accent"
          aria-expanded={historyOpen}
          onClick={() => setHistoryOpen(!historyOpen)}
        >
          <ClockCounterClockwiseIcon size={16} />
          {historyOpen ? "收起记录" : "版本记录"}
        </Button>
      </div>
      {historyOpen && (
        <div className="max-h-36 overflow-y-auto rounded-b-lg bg-sunken px-3 text-xs">
          {history.length === 0 && <p className="py-2 text-muted">本款还没有素材版本记录。</p>}
          {history.map((row) => (
            <div
              key={row.version}
              className="grid grid-cols-[64px_134px_1fr] gap-2 border-b border-line py-2 last:border-0"
            >
              <span className="font-medium">第 {row.version} 版</span>
              <time className="text-muted" dateTime={row.createdAt}>
                {row.createdAt.replace("T", " ")}
              </time>
              <span className="break-all">{row.summary}</span>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

function MaterialChanges({ review }: { review: MaterialReview }): ReactElement {
  const { issues, images } = review;
  const identical =
    review.title === review.nextTitle && images.every((image) => image.kind === "unchanged");
  return (
    <>
      <MaterialHistoryPanel review={review} />
      {issues.length > 0 && (
        <ul role="alert" className="mt-2 rounded-lg bg-attention-soft px-3 py-2 text-attention">
          {issues.map((issue, i) => (
            <li key={i} className="break-all">
              {issue}
            </li>
          ))}
        </ul>
      )}
      {review.legacy && (
        <p className="mt-2 text-attention">
          旧版没有记录图片指纹，无法判断同名图片是否被替换。请逐张查看，确认后以当前图片为准。
        </p>
      )}
      {review.protected && (
        <p className="mt-2 text-attention">
          本款有创建或发布记录。采纳不会更新妙手采集箱，也不会解除重复发布限制。
        </p>
      )}
      {identical && !issues.length && (
        <p role="status" className="mt-2 text-success">
          {review.changed
            ? "本次复核与原记录一致。采纳后会清除待核对提示。"
            : "本款没有需要采纳的变化。"}
        </p>
      )}
      <TitleComparison review={review} />
      {images.length ? (
        <ImageComparison review={review} />
      ) : (
        <p className="py-4 text-muted">没有可核对的图片。</p>
      )}
    </>
  );
}

function TitleComparison({ review }: { review: MaterialReview }): ReactElement {
  const { manualTitle, title, nextTitle, fileTitle } = review;
  const showFile = manualTitle && !!fileTitle && title !== fileTitle;
  return (
    <dl
      data-selectable
      className="my-3 grid grid-cols-[88px_1fr] gap-x-2 gap-y-1 rounded-lg bg-sunken px-3 py-2 break-all [&_dt]:text-muted"
    >
      <dt>{manualTitle ? "保留手工标题" : "本机标题"}</dt>
      <dd className="text-ink">{title || "未填写"}</dd>
      {showFile && (
        <>
          <dt>文件标题</dt>
          <dd>
            {fileTitle} <span className="text-muted">（不采用）</span>
          </dd>
        </>
      )}
      {nextTitle !== title && (
        <>
          <dt>采纳后标题</dt>
          <dd className="font-medium text-accent">{nextTitle || "未填写"}</dd>
        </>
      )}
    </dl>
  );
}

const KIND_COLOR: Record<MaterialImage["kind"], string> = {
  added: "text-success",
  removed: "text-danger",
  replaced: "text-accent",
  unknown: "text-attention",
  unchanged: "text-muted",
};

function ImageComparison({ review }: { review: MaterialReview }): ReactElement {
  const [preview, setPreview] = useState("");
  const trigger = useRef<HTMLButtonElement | null>(null);
  const { images } = review;
  const count = images.filter((row) => !!row.after).length;
  const close = (): void => {
    setPreview("");
    const button = trigger.current;
    requestAnimationFrame(() => button?.focus({ preventScroll: true }));
  };

  return (
    <>
      <div className="flex items-center gap-4">
        <h3 className="font-semibold text-ink">图片顺序 · {count} 张</h3>
        <span>{imageChangeSummary(images)}</span>
        {count > 0 && <span className="ml-auto text-xs text-muted">点击文件名查看当前图片</span>}
      </div>
      <table className="w-full table-fixed text-left">
        <thead className="border-b border-line text-xs text-muted [&_th]:py-2 [&_th]:font-medium">
          <tr>
            <th className="w-12">顺序</th>
            <th>文件名</th>
            <th className="w-20">变化</th>
            <th className="w-[25%]">原记录</th>
            <th className="w-[25%]">文件夹现状</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line [&_td]:py-2 [&_td]:pr-2">
          {images.map((image, index) => (
            <tr key={image.name}>
              <td className="text-muted">{!image.after ? "—" : index ? index + 1 : "首图"}</td>
              <td>
                {image.after ? (
                  <button
                    type="button"
                    aria-label={`查看当前图片 ${image.name}`}
                    aria-haspopup="dialog"
                    className="flex max-w-full items-center gap-1.5 rounded text-left text-accent hover:underline"
                    onClick={(event) => {
                      trigger.current = event.currentTarget;
                      setPreview(image.name);
                    }}
                  >
                    <span className="break-all">{image.name}</span>
                    <MagnifyingGlassPlusIcon className="shrink-0" size={14} />
                  </button>
                ) : (
                  <span className="break-all text-muted">{image.name}</span>
                )}
              </td>
              <td className={KIND_COLOR[image.kind]}>{IMAGE_CHANGES[image.kind]}</td>
              <td className="text-xs text-muted">{describeMaterialSize(image.before)}</td>
              <td className="text-xs text-ink">{describeMaterialSize(image.after)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {preview && <MaterialPreview name={preview} review={review} onClose={close} />}
    </>
  );
}

interface PreviewProps {
  review: MaterialReview;
  name: string;
  onClose: () => void;
}

function MaterialPreview({ name, review, onClose }: PreviewProps): ReactElement {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const { id, token } = review;
  useEffect(() => {
    let current = true;
    getMaterialThumbnail(id, token, name).then(
      (src) => current && setUrl(src),
      (cause) => current && setError(messageOf(cause)),
    );
    return () => {
      current = false;
    };
  }, [id, token, name]);

  return (
    <Dialog
      open
      title="当前图片"
      onClose={onClose}
      className="w-[780px]"
      footer={<Button onClick={onClose}>返回核对</Button>}
    >
      <p className="mb-2 break-all" data-selectable>
        {name}
      </p>
      <div className="grid h-[min(640px,calc(84vh-176px))] place-items-center rounded-lg bg-sunken">
        {error ? (
          <p role="alert" className="break-all px-5 text-danger">
            {error}
          </p>
        ) : url ? (
          <img
            src={url}
            alt={name}
            className="h-[min(640px,calc(84vh-176px))] w-full object-contain"
            onError={() => setError("无法显示图片，请返回并重新核对。")}
          />
        ) : (
          <p role="status">正在读取图片…</p>
        )}
      </div>
    </Dialog>
  );
}

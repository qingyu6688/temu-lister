import { useEffect, useMemo, useRef, useState } from "react";

import { canPickFiles, pickSavePath } from "@/api/system";
import { BatchProgress } from "@/components/products/BatchProgress";
import { Thumb } from "@/components/Thumb";
import { BatchResults } from "@/components/ui/BatchResults";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { useBatchCheck } from "@/hooks/useBatchCheck";
import { showError, showInfo } from "@/stores/toast";
import type { PreviewItem } from "@/types";
import { previewBatch } from "@/utils/batchPages";

interface PreviewDialogProps {
  report: PreviewItem[];
  onClose: () => void;
  onLocate: (id: number) => void;
  onCheck: () => boolean;
}

export function PreviewDialog({ report, onClose, onLocate, onCheck }: PreviewDialogProps) {
  const [busy, setBusy] = useState(false);
  const exporting = useRef(false);
  const cancelled = useRef(false);
  const { run, progress, cancel } = useBatchCheck();
  const batch = useMemo(() => previewBatch(report), [report]);
  const failed = batch.problems.length;

  useEffect(
    () => () => {
      cancelled.current = true;
    },
    [],
  );

  const close = (): void => {
    if (!exporting.current) return onClose();
    // 原生路径框也可能还未返回，此时不能在关闭之后继续启动导出。
    cancelled.current = true;
    void cancel();
  };

  const save = async (): Promise<void> => {
    if (exporting.current || !onCheck()) return;
    exporting.current = true;
    cancelled.current = false;
    setBusy(true);
    try {
      const path = canPickFiles ? await pickSavePath("商品预览.json", "json") : "";
      if (path === null || cancelled.current || !onCheck()) return;
      const result = await run("export", batch.exportIds, path);
      if (result) showInfo(`已导出到 ${result.path}`);
    } catch (error) {
      showError(error);
    } finally {
      exporting.current = false;
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={close}
      title={busy ? `导出全部 ${report.length} 款商品` : `预览 ${report.length} 款商品`}
      description={
        busy
          ? "导出前会重新检查全部商品。取消后返回预览。"
          : failed === 0
            ? "本地校验全部通过。店铺、站点和模板在发布确认页核对。"
            : `${failed} 款需要处理，${report.length - failed} 款通过本地校验。筛选和翻页不影响导出范围。`
      }
      className="w-[820px]"
      footer={
        progress ? null : busy ? (
          <Button onClick={close}>取消导出</Button>
        ) : (
          <>
            <Button disabled={!report.length} onClick={() => void save()}>
              导出全部 {report.length} 款（JSON）
            </Button>
            <Button variant="primary" onClick={onClose}>
              关闭
            </Button>
          </>
        )
      }
    >
      {progress ? (
        <BatchProgress progress={progress} onCancel={cancel} />
      ) : busy ? (
        <p role="status" className="py-4 text-muted">
          正在准备导出…
        </p>
      ) : null}
      {/* 保留结果组件，导出结束或取消后仍停留在刚才的问题页。 */}
      <div hidden={busy}>
        <BatchResults batch={batch} problemLabel="只看问题">
          {(rows) => (
            <table className="w-full table-fixed text-left">
              <thead className="border-b border-line text-xs text-muted">
                <tr>
                  <th className="w-15 py-2 font-normal">首图</th>
                  <th className="font-normal">标题</th>
                  <th className="w-32 font-normal">货号</th>
                  <th className="w-14 font-normal">图片</th>
                  <th className="w-52 font-normal">校验</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <tr key={item.id} className="border-b border-line align-top">
                    <td className="py-2.5">
                      <Thumb
                        kind="product"
                        id={item.coverImageId}
                        alt=""
                        className="size-11 rounded-md"
                      />
                    </td>
                    <td className="py-2.5 pr-4">
                      <p
                        data-selectable
                        className="line-clamp-3 break-words text-ink"
                        title={item.title}
                      >
                        {item.title || "还没有标题"}
                      </p>
                      <p className="truncate text-xs text-muted">{item.folderName}</p>
                    </td>
                    <td data-selectable className="truncate py-2.5 pr-3" title={item.sku}>
                      {item.sku}
                    </td>
                    <td className="py-2.5">{item.imageCount}</td>
                    <td className="break-words py-2.5">
                      {item.issues.length === 0 && <span className="text-muted">通过</span>}
                      {item.issues.map((issue) => (
                        <p key={issue} className="text-attention">
                          {issue}
                        </p>
                      ))}
                      {item.issues.length > 0 && (
                        <button
                          type="button"
                          onClick={() => onLocate(item.id)}
                          className="mt-0.5 rounded text-ink underline underline-offset-3 hover:text-accent"
                        >
                          去处理
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </BatchResults>
      </div>
    </Dialog>
  );
}

import { useState } from "react";

import { exportPreview } from "@/api/products";
import { canPickFiles, pickSavePath } from "@/api/system";
import { Thumb } from "@/components/Thumb";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { showError, showInfo } from "@/stores/toast";
import type { PreviewItem } from "@/types";

interface PreviewDialogProps {
  report: PreviewItem[];
  onClose: () => void;
  onLocate: (id: number) => void;
  onCheck: () => boolean;
}

export function PreviewDialog({ report, onClose, onLocate, onCheck }: PreviewDialogProps) {
  const [busy, setBusy] = useState(false);
  const failed = report.filter((item) => item.issues.length > 0);
  // 有问题的排在前面，不用在长列表里找
  const sorted = [...failed, ...report.filter((item) => item.issues.length === 0)];

  const save = async (): Promise<void> => {
    if (!onCheck()) return;
    setBusy(true);
    try {
      const path = canPickFiles ? await pickSavePath("商品预览.json", "json") : "";
      if (path === null || !onCheck()) return;
      const result = await exportPreview(
        report.map((item) => item.id),
        path,
      );
      showInfo(`已导出到 ${result.path}`);
    } catch (error) {
      showError(error);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title={`预览 ${report.length} 款商品`}
      description={
        failed.length === 0
          ? "本地校验全部通过。店铺、站点和模板在发布确认页核对。"
          : `${failed.length} 款需要处理，其余通过本地校验。`
      }
      className="w-[820px]"
      footer={
        <>
          <Button disabled={busy} onClick={() => void save()}>
            导出预览 JSON
          </Button>
          <Button variant="primary" onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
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
          {sorted.map((item) => (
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
                <p data-selectable className="line-clamp-3 text-ink">
                  {item.title || "还没有标题"}
                </p>
                <p className="truncate text-xs text-muted">{item.folderName}</p>
              </td>
              <td data-selectable className="truncate py-2.5 pr-3">
                {item.sku}
              </td>
              <td className="py-2.5">{item.imageCount}</td>
              <td className="py-2.5">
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
    </Dialog>
  );
}

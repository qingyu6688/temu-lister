import { FolderOpenIcon, XIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { openProductFolder } from "@/api/products";
import { Button } from "@/components/ui/Button";
import { Field, TextArea, TextInput } from "@/components/ui/Field";
import { useProductStore } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { ProductDetail } from "@/types";
import { cn } from "@/utils/cn";
import { TITLE_MAX_LENGTH } from "@/utils/constants";

import { ImageStrip } from "./ImageStrip";
import { MaterialDialog } from "./MaterialDialog";

export function ProductInspector({ detail }: { detail: ProductDetail }) {
  return (
    <aside
      aria-label="商品详情"
      className="panel flex min-h-0 animate-pop flex-col overflow-hidden rounded-xl"
    >
      {/* 换商品时重置图片选择等局部状态；外框不重建，避免每次都重新淡入 */}
      <Editor key={detail.id} detail={detail} />
    </aside>
  );
}

function Editor({ detail }: { detail: ProductDetail }) {
  const { drafts, savingIds, reorderingIds, setDraft, discardDraft, save, reorder, close } =
    useProductStore();
  const [reviewing, setReviewing] = useState(false);
  const { queue, queueError, syncing } = usePublishStore();
  const saving = savingIds.includes(detail.id);
  const reviewBlocked =
    saving || reorderingIds.includes(detail.id) || syncing || !!queue?.running || !!queueError;

  const saved = { title: detail.title, sku: detail.sku };
  const draft = drafts[detail.id];
  const { title, sku } = draft ?? saved;
  const tooLong = title.length > TITLE_MAX_LENGTH;

  const change = (next: Partial<typeof saved>): void => {
    const value = { title, sku, ...next };
    // 保存途中手动改回原值也算一次新编辑，不能被即将返回的旧请求覆盖。
    if (!saving && value.title === saved.title && value.sku === saved.sku) discardDraft(detail.id);
    else setDraft(detail.id, value);
  };

  const submit = async (): Promise<void> => {
    if (await save()) showInfo("已保存");
  };

  return (
    <>
      <header className="flex h-12 shrink-0 items-center gap-1 pr-2 pl-4">
        <h2
          className="mr-auto min-w-0 truncate text-[15px] font-semibold text-ink"
          title={detail.folderPath}
        >
          {detail.folderName}
        </h2>
        <Button
          variant={detail.reviewPending ? "primary" : "ghost"}
          disabled={reviewBlocked}
          onClick={() => {
            if (draft) return showError("请先保存或还原当前款的修改");
            setReviewing(true);
          }}
        >
          核对素材
        </Button>
        <Button
          variant="ghost"
          square
          aria-label="打开源文件夹"
          title="打开源文件夹"
          onClick={() => void openProductFolder(detail.id).catch(showError)}
        >
          <FolderOpenIcon size={17} />
        </Button>
        <Button variant="ghost" square aria-label="关闭详情" title="关闭详情" onClick={close}>
          <XIcon size={16} />
        </Button>
      </header>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pb-4 pr-2 pl-4 [scrollbar-gutter:stable]">
        {detail.issues.length > 0 && (
          <section className="rounded-lg bg-attention-soft px-3 py-1.5 text-xs leading-5 text-attention">
            <h3 className="font-semibold">发布前需处理</h3>
            <ul className="mt-0.5">
              {detail.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          </section>
        )}
        <ImageStrip
          locked={!detail.canReorder}
          reviewPending={detail.reviewPending}
          reordering={reorderingIds.includes(detail.id)}
          images={detail.images}
          onReorder={(ids) => void reorder(ids)}
        />
        <Field
          label="英文标题"
          hint={
            <span className={cn(tooLong && "font-medium text-danger")}>
              {title.length} / {TITLE_MAX_LENGTH}
            </span>
          }
        >
          {(id) => (
            <TextArea
              id={id}
              rows={3}
              value={title}
              placeholder="填写商品英文标题"
              aria-invalid={tooLong}
              onChange={(event) => change({ title: event.target.value })}
            />
          )}
        </Field>
        <Field label="货号" hint="用作 SKU 前缀">
          {(id) => (
            <TextInput
              id={id}
              value={sku}
              onChange={(event) => change({ sku: event.target.value })}
            />
          )}
        </Field>
      </div>

      {reviewing && (
        <MaterialDialog
          id={detail.id}
          onClose={() => setReviewing(false)}
          onAccepted={() => {
            setReviewing(false);
            showInfo("本机素材已更新，发布记录保持不变");
            void useProductStore.getState().refreshMaterials().catch(showError);
          }}
        />
      )}
      {draft && (
        <footer className="flex shrink-0 items-center gap-2 border-t border-line px-4 py-3">
          <span className="mr-auto text-muted">有未保存的修改</span>
          <Button variant="ghost" disabled={saving} onClick={() => discardDraft(detail.id)}>
            还原
          </Button>
          <Button variant="primary" disabled={saving} onClick={() => void submit()}>
            {saving ? "正在保存" : "保存"}
          </Button>
        </footer>
      )}
    </>
  );
}

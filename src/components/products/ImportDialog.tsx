import { useState, type FormEvent } from "react";

import { canPickFiles, pickCsv, pickFolder } from "@/api/system";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, TextInput } from "@/components/ui/Field";
import { useCoverDefaults } from "@/stores/coverDefaults";
import { useProductStore } from "@/stores/products";
import { showError } from "@/stores/toast";
import type { ImportResult } from "@/types";
import { messageOf } from "@/utils/errors";

import { CoverDefaultsControl } from "./CoverDefaultsControl";

const FORM_ID = "import-form";

/** 关闭后由父组件卸载，下次打开就是全新状态。 */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const importFolder = useProductStore((state) => state.importFolder);
  const { busy: savingRule, rule } = useCoverDefaults();
  const [path, setPath] = useState("");
  const [titleCsv, setTitleCsv] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);

  const browse = async (pick: () => Promise<string | null>, apply: (value: string) => void) => {
    try {
      const picked = await pick();
      if (picked) apply(picked);
    } catch (reason) {
      showError(reason);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || savingRule || !rule || !path.trim()) return;
    setBusy(true);
    setError("");
    try {
      setResult(await importFolder(path, titleCsv));
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(false);
    }
  };

  if (result) {
    return (
      <Dialog
        open
        onClose={onClose}
        title="导入完成"
        description={`新增 ${result.created} 款，更新 ${result.updated} 款。${result.pending ? `另有 ${result.pending} 款保留原记录，可在「素材待核对」中查看。` : ""}`}
        footer={
          <Button variant="primary" onClick={onClose}>
            查看商品
          </Button>
        }
      >
        {result.warnings.length > 0 && (
          <section>
            <h3 className="mb-1.5 font-medium text-ink">有 {result.warnings.length} 处需要留意</h3>
            <ul data-selectable className="max-h-52 space-y-1 overflow-y-auto text-attention">
              {result.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </section>
        )}
      </Dialog>
    );
  }

  return (
    <Dialog
      open
      onClose={() => !busy && onClose()}
      title="导入商品文件夹"
      description="选择总目录，里面每个子文件夹是一款商品。"
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            取消
          </Button>
          <Button
            type="submit"
            form={FORM_ID}
            variant="primary"
            disabled={busy || savingRule || !rule || path.trim() === ""}
          >
            {busy ? "正在读取图片" : "开始导入"}
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={(event) => void submit(event)} className="space-y-4">
        <Field label="总目录">
          {(id) => (
            <div className="flex gap-2">
              <TextInput
                id={id}
                value={path}
                onChange={(event) => setPath(event.target.value)}
                placeholder="例如 D:\商品图\12月新款"
                aria-invalid={error !== ""}
              />
              {canPickFiles && (
                <Button onClick={() => void browse(() => pickFolder("选择总目录"), setPath)}>
                  浏览
                </Button>
              )}
            </div>
          )}
        </Field>
        <Field label="标题 CSV" hint="可选，补没有 title.txt 的款式">
          {(id) => (
            <div className="flex gap-2">
              <TextInput
                id={id}
                value={titleCsv}
                onChange={(event) => setTitleCsv(event.target.value)}
                placeholder="两列：文件夹、标题"
              />
              {canPickFiles && (
                <Button onClick={() => void browse(pickCsv, setTitleCsv)}>浏览</Button>
              )}
            </div>
          )}
        </Field>
        <CoverDefaultsControl disabled={busy} />
        {error && (
          <p role="alert" className="text-danger">
            {error}
          </p>
        )}
        <ul className="list-disc space-y-1 pl-4 text-muted">
          <li>款式文件夹里有 title.txt 时，用它作为英文标题。</li>
          <li>只读取原图，不会修改或移动文件。</li>
          <li>重复导入会更新图片，手工改过的标题和图片顺序保留。</li>
        </ul>
      </form>
    </Dialog>
  );
}

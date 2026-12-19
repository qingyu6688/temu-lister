import { useState, type FormEvent } from "react";

import { applyCoverDefaults, setProductCovers } from "@/api/products";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, TextInput } from "@/components/ui/Field";
import { useCoverDefaults } from "@/stores/coverDefaults";
import { getSelectionIssue, useProductStore } from "@/stores/products";
import { showInfo } from "@/stores/toast";
import { messageOf } from "@/utils/errors";

const FORM_ID = "cover-form";

interface CoverDialogProps {
  ids: number[];
  onClose: () => void;
}

export function CoverDialog({ ids, onClose }: CoverDialogProps) {
  const reload = useProductStore((state) => state.reload);
  const { rule, busy: savingRule } = useCoverDefaults();
  const [preferDefault, setPreferDefault] = useState(true);
  const usePreset = rule?.enabled && preferDefault;
  const [position, setPosition] = useState("2");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const value = Number(position);
  const valid = !savingRule && (usePreset || (Number.isInteger(value) && value >= 1));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!valid || busy) return;
    const issue = getSelectionIssue(ids);
    if (issue) {
      setError(issue);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { updated, skipped } = usePreset
        ? await applyCoverDefaults(ids, rule.position)
        : await setProductCovers(ids, value);
      await reload();
      const note = skipped.length > 0 ? `，${skipped.length} 款张数不足或不可排图，已跳过` : "";
      showInfo(`已设置 ${updated} 款的首图${note}`);
      onClose();
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={() => !busy && onClose()}
      title={`批量设置 ${ids.length} 款的首图`}
      description="张数不足、已创建或素材待核对的款式会跳过。"
      footer={
        <>
          <Button variant="ghost" disabled={busy} onClick={onClose}>
            取消
          </Button>
          <Button type="submit" form={FORM_ID} variant="primary" disabled={busy || !valid}>
            设为首图
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={(event) => void submit(event)}>
        {rule?.enabled && (
          <label className="mb-3 flex items-center gap-2 text-ink">
            <input
              type="checkbox"
              checked={preferDefault}
              disabled={busy || savingRule}
              onChange={(event) => setPreferDefault(event.target.checked)}
              className="size-4 accent-accent"
            />
            应用默认主图（按文件名顺序取第 {rule.position} 张）
          </label>
        )}
        {!usePreset && (
          <Field label="使用第几张图片" hint="按当前排图顺序">
            {(id) => (
              <TextInput
                id={id}
                type="number"
                disabled={busy}
                min={1}
                value={position}
                onChange={(event) => setPosition(event.target.value)}
              />
            )}
          </Field>
        )}
        {error && (
          <p role="alert" className="mt-3 text-danger">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}

import { useState, type FormEvent } from "react";

import { setProductCovers } from "@/api/products";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Field, TextInput } from "@/components/ui/Field";
import { useProductStore } from "@/stores/products";
import { showInfo } from "@/stores/toast";
import { messageOf } from "@/utils/errors";

const FORM_ID = "cover-form";

interface CoverDialogProps {
  ids: number[];
  onClose: () => void;
}

export function CoverDialog({ ids, onClose }: CoverDialogProps) {
  const reload = useProductStore((state) => state.reload);
  const [position, setPosition] = useState("2");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const value = Number(position);
  const valid = Number.isInteger(value) && value >= 1;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { updated, skipped } = await setProductCovers(ids, value);
      await reload();
      const note = skipped.length > 0 ? `，${skipped.length} 款张数不够或已创建，已跳过` : "";
      showInfo(`已更换 ${updated} 款的首图${note}`);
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
      onClose={onClose}
      title={`批量设置 ${ids.length} 款的首图`}
      description="按当前图片顺序，把每款的同一张图移到最前面。"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            取消
          </Button>
          <Button type="submit" form={FORM_ID} variant="primary" disabled={busy || !valid}>
            设为首图
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={(event) => void submit(event)}>
        <Field label="使用第几张图片" hint="张数不够的款式会跳过">
          {(id) => (
            <TextInput
              id={id}
              type="number"
              min={1}
              value={position}
              onChange={(event) => setPosition(event.target.value)}
            />
          )}
        </Field>
        {error && (
          <p role="alert" className="mt-3 text-danger">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}

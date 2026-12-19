import { XIcon } from "@phosphor-icons/react";
import { Dialog as Primitive } from "radix-ui";
import type { ReactNode } from "react";

import { cn } from "@/utils/cn";

import { Button } from "./Button";

/** 默认会聚焦右上角的关闭按钮，按回车就把窗口关了；改为聚焦输入框或底部第一个按钮。 */
function focusFirstControl(event: Event) {
  const content = event.currentTarget;
  if (!(content instanceof HTMLElement)) return;
  const target =
    content.querySelector<HTMLElement>("input, textarea") ??
    content.querySelector<HTMLElement>("footer button");
  if (target) {
    event.preventDefault();
    target.focus();
  }
}

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children?: ReactNode;
  footer: ReactNode;
  className?: string;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  className,
}: DialogProps) {
  return (
    <Primitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-overlay bg-[rgb(20_60_110/0.28)]" />
        <Primitive.Content
          aria-describedby={description ? undefined : ""}
          onOpenAutoFocus={focusFirstControl}
          className={cn(
            "fixed inset-0 z-overlay m-auto flex h-fit max-h-[84vh] w-[480px] animate-pop flex-col panel-overlay rounded-xl outline-none",
            className,
          )}
        >
          <header className="flex items-start justify-between gap-4 px-5 pt-4 pb-3">
            <div>
              <Primitive.Title className="text-[15px] font-semibold text-ink">
                {title}
              </Primitive.Title>
              {description && (
                <Primitive.Description className="mt-1 text-muted">
                  {description}
                </Primitive.Description>
              )}
            </div>
            <Button variant="ghost" square onClick={onClose} aria-label="关闭" className="-mr-2">
              <XIcon size={16} />
            </Button>
          </header>
          {children && <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-4">{children}</div>}
          {footer !== null && (
            <footer className="flex justify-end gap-2 border-t border-line px-5 py-3">
              {footer}
            </footer>
          )}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

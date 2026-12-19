import { CheckCircleIcon, WarningCircleIcon, XIcon } from "@phosphor-icons/react";

import { useToastStore } from "@/stores/toast";

export function Toaster() {
  const { toasts, dismiss } = useToastStore();
  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed top-14 left-1/2 z-toast flex -translate-x-1/2 flex-col items-center gap-2"
    >
      {toasts.map((toast) => (
        <div
          key={toast.id}
          role={toast.tone === "error" ? "alert" : "status"}
          className="pointer-events-auto flex max-w-[520px] animate-pop items-center gap-2 glass-strong rounded-full py-2 pr-2 pl-3.5 text-ink"
        >
          {toast.tone === "error" ? (
            <WarningCircleIcon size={17} weight="fill" className="shrink-0 text-danger" />
          ) : (
            <CheckCircleIcon size={17} weight="fill" className="shrink-0 text-success" />
          )}
          <span data-selectable>{toast.text}</span>
          <button
            type="button"
            aria-label="关闭提示"
            onClick={() => dismiss(toast.id)}
            className="ml-1 rounded p-1 text-muted hover:text-ink"
          >
            <XIcon size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

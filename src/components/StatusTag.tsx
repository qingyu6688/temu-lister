import { useStatusLabel } from "@/hooks/useStatusLabel";
import type { ProductStatus } from "@/types";
import { cn } from "@/utils/cn";
import { getStatusTone, type StatusTone } from "@/utils/status";

const TONES: Record<StatusTone, string> = {
  attention: "bg-attention-soft text-attention",
  success: "bg-success-soft text-success",
  neutral: "bg-canvas text-body",
};

export function StatusTag({ status }: { status: ProductStatus }) {
  const labelOf = useStatusLabel();
  return (
    <span
      className={cn(
        "inline-block shrink-0 rounded px-1.5 py-0.5 text-xs leading-4 font-medium",
        TONES[getStatusTone(status)],
      )}
    >
      {labelOf(status)}
    </span>
  );
}

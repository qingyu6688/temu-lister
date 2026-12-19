import { Button } from "@/components/ui/Button";
import type { CheckStatus } from "@/types/batch";
import { cn } from "@/utils/cn";

interface BatchProgressProps {
  progress: CheckStatus;
  onCancel: () => void;
  resuming?: boolean;
}

function stageText(progress: CheckStatus): string {
  if (progress.state === "cancelling") return "正在停止校验…";
  if (progress.phase === "writing") return "正在保存文件…";
  if (progress.phase === "finishing") {
    return progress.kind === "plan" ? "正在核对图片内容…" : "正在整理结果…";
  }
  return "正在校验商品和图片";
}

export function BatchProgress({ progress, onCancel, resuming }: BatchProgressProps) {
  const { total, done, issues, kind, state, phase } = progress;
  const stopping = state === "cancelling";
  const writing = phase === "writing";
  const percent = total > 0 ? Math.floor((done / total) * 100) : 0;
  return (
    <section className="pt-2" aria-label="批量校验">
      <div className="mb-2.5 flex items-center justify-between">
        <p role="status" className="font-medium text-ink">
          {stageText(progress)}
        </p>
        <span className="font-semibold text-accent">{percent}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="已校验商品"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={done}
        className="h-2 overflow-hidden rounded-full bg-line"
      >
        <div
          className="h-full origin-left rounded-full bg-accent transition-transform duration-150"
          style={{ transform: `scaleX(${done / Math.max(1, total)})` }}
        />
      </div>
      <div className="mt-2 flex justify-between text-xs text-muted">
        <span>
          已校验 {done} / {total} 款
        </span>
        <span className={cn(issues > 0 && "text-attention")}>
          {kind === "plan" ? "本次跳过" : "需处理"} {issues} 款
        </span>
      </div>
      <div className="mt-5 flex items-center justify-between gap-3 border-t border-line pt-3.5">
        <p className="text-xs text-muted">
          {writing
            ? "即将完成，文件保存期间不能取消。"
            : kind === "export"
              ? "取消会保留原文件。"
              : resuming
                ? "取消核对不会提交商品或修改原批次。"
                : "取消会保留勾选，不会提交商品。"}
        </p>
        <Button onClick={onCancel} disabled={stopping || writing}>
          {stopping ? "正在取消" : kind === "export" ? "取消导出" : "取消校验"}
        </Button>
      </div>
    </section>
  );
}

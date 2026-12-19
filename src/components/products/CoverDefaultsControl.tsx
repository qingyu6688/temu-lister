import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Field";
import { useCoverDefaults } from "@/stores/coverDefaults";
import type { ImageItem } from "@/types";
import { cn } from "@/utils/cn";
import { CAROUSEL_MAX_IMAGES } from "@/utils/constants";

interface CoverDefaultsProps {
  disabled?: boolean;
  images?: ImageItem[];
  onApply?: (index: number) => void;
}

const positions = Array.from({ length: CAROUSEL_MAX_IMAGES }, (_, index) => index + 1);

export function CoverDefaultsControl({ disabled, images, onApply }: CoverDefaultsProps) {
  const { rule, busy, error, load, save } = useCoverDefaults();
  if (!rule) {
    return error ? (
      <div role="alert" className="text-danger">
        {error}
        <Button variant="ghost" onClick={() => void load()}>
          重试
        </Button>
      </div>
    ) : (
      <p className="text-xs text-muted">正在读取默认主图…</p>
    );
  }

  const { enabled, position } = rule;
  const index = images?.findIndex((image) => image.sourcePosition === position) ?? -1;
  const unavailable = busy || disabled;
  const hint = enabled
    ? "新款按文件名顺序选图，张数不足用第 1 张。"
    : "新款使用第 1 张，开启后可指定序号。";

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          disabled={unavailable}
          className="inline-flex items-center gap-2 font-medium text-ink disabled:opacity-50"
          onClick={() => void save({ enabled: !enabled, position })}
        >
          默认主图
          <span
            className={cn(
              "rounded-full p-0.5 w-8 transition-colors",
              enabled ? "bg-accent" : "bg-muted/45",
            )}
          >
            <span
              className={cn(
                "block size-3.5 rounded-full bg-white transition-transform",
                enabled && "translate-x-3.5",
              )}
            />
          </span>
        </button>
        <Select
          className="h-7 w-22 px-1.5 disabled:bg-transparent disabled:text-muted"
          aria-label="默认主图序号"
          value={enabled ? position : 1}
          disabled={unavailable || !enabled}
          onChange={(event) => void save({ enabled, position: Number(event.target.value) })}
        >
          {positions.map((n) => (
            <option key={n} value={n}>
              第 {n} 张
            </option>
          ))}
        </Select>
        {images && enabled && (
          <Button
            className="ml-auto h-7 px-2 text-xs"
            disabled={unavailable || !onApply || index <= 0}
            onClick={() => onApply?.(index)}
            title={images[index]?.fileName}
          >
            {index < 0 ? "张数不足" : index === 0 ? "已是主图" : "应用本款"}
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
      {(!images || enabled) && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

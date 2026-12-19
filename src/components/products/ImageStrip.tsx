import { ArrowLeftIcon, ArrowRightIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { Thumb } from "@/components/Thumb";
import { Button } from "@/components/ui/Button";
import { useDragOrder } from "@/hooks/useDragOrder";
import type { ImageItem } from "@/types";
import { cn } from "@/utils/cn";

interface ImageStripProps {
  images: ImageItem[];
  locked: boolean;
  reviewPending?: boolean;
  reordering: boolean;
  onReorder: (imageIds: number[]) => void;
}

export function ImageStrip({
  images,
  locked,
  reviewPending,
  reordering,
  onReorder,
}: ImageStripProps) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const order = useDragOrder(
    images.map((image) => image.id),
    onReorder,
    !locked && !reordering,
  );

  const found = images.findIndex((image) => image.id === selectedId);
  const index = found < 0 ? 0 : found;
  const selected = images[index];
  if (!selected) return <p className="text-muted">这款商品没有图片</p>;

  return (
    <div>
      <div className="grid grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] gap-2 [--preview:clamp(130px,21vh,198px)]">
        <Thumb
          kind="product"
          id={selected.id}
          size="large"
          alt={selected.fileName}
          className="h-(--preview) w-full rounded-lg [&_img]:object-contain"
        />
        <ol className="grid h-(--preview) grid-cols-3 content-start gap-2 overflow-y-auto p-1">
          {images.map((image, position) => (
            <li
              key={image.id}
              {...order.itemProps(position)}
              className={cn("transition-opacity", order.isDragging(position) && "opacity-40")}
            >
              <button
                type="button"
                aria-label={`第 ${position + 1} 张，${image.fileName}`}
                aria-pressed={position === index}
                onClick={() => setSelectedId(image.id)}
                className={cn(
                  "relative block w-full rounded-md outline-2 outline-offset-1",
                  position === index ? "outline-accent" : "outline-transparent",
                  order.isTarget(position) && "outline-dashed outline-ink",
                )}
              >
                <Thumb
                  kind="product"
                  id={image.id}
                  alt=""
                  className="aspect-square w-full rounded-md"
                />
                {position === 0 && (
                  <span className="absolute bottom-0 left-0 rounded-tr-md rounded-bl-md bg-accent px-1 py-px text-[10px] text-white">
                    首图
                  </span>
                )}
              </button>
            </li>
          ))}
        </ol>
      </div>
      <p className="mt-1.5 flex justify-between gap-3 text-xs text-muted">
        <span className="truncate" data-selectable>
          {selected.fileName}
        </span>
        <span className="shrink-0">
          {selected.width} × {selected.height}
        </span>
      </p>

      <div className="mt-2 flex items-center gap-1.5">
        <Button disabled={locked || reordering || index === 0} onClick={() => order.move(index, 0)}>
          设为首图
        </Button>
        <Button
          square
          aria-label="前移"
          title="前移"
          disabled={locked || reordering || index === 0}
          onClick={() => order.move(index, index - 1)}
        >
          <ArrowLeftIcon size={15} />
        </Button>
        <Button
          square
          aria-label="后移"
          title="后移"
          disabled={locked || reordering || index === images.length - 1}
          onClick={() => order.move(index, index + 1)}
        >
          <ArrowRightIcon size={15} />
        </Button>
        <span className="ml-auto text-xs text-muted">
          {reordering
            ? "正在保存顺序"
            : reviewPending
              ? "请先核对素材"
              : locked
                ? "创建后不可排图"
                : "拖动排序，自动保存"}
        </span>
      </div>
    </div>
  );
}

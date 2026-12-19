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
  onReorder: (imageIds: number[]) => void;
}

export function ImageStrip({ images, locked, onReorder }: ImageStripProps) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const order = useDragOrder(
    images.map((image) => image.id),
    onReorder,
    !locked,
  );

  const found = images.findIndex((image) => image.id === selectedId);
  const index = found < 0 ? 0 : found;
  const selected = images[index];
  if (!selected) return <p className="text-muted">这款商品没有图片</p>;

  return (
    <div>
      <div className="relative">
        <Thumb
          kind="product"
          id={selected.id}
          size="large"
          alt={selected.fileName}
          className="aspect-square max-h-72 w-full rounded-xl [&_img]:object-contain"
        />
        <p className="mt-1.5 flex justify-between gap-3 text-xs text-muted">
          <span className="truncate" data-selectable>
            {selected.fileName}
          </span>
          <span className="shrink-0">
            {selected.width} × {selected.height}
          </span>
        </p>
      </div>

      <ol className="mt-2.5 grid grid-cols-6 gap-1.5">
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
                <span className="absolute bottom-0 left-0 rounded-tr-md rounded-bl-md bg-accent px-1.5 py-px text-[11px] text-white">
                  首图
                </span>
              )}
            </button>
          </li>
        ))}
      </ol>

      <div className="mt-2.5 flex items-center gap-1.5">
        <Button disabled={locked || index === 0} onClick={() => order.move(index, 0)}>
          设为首图
        </Button>
        <Button
          square
          aria-label="前移"
          title="前移"
          disabled={locked || index === 0}
          onClick={() => order.move(index, index - 1)}
        >
          <ArrowLeftIcon size={15} />
        </Button>
        <Button
          square
          aria-label="后移"
          title="后移"
          disabled={locked || index === images.length - 1}
          onClick={() => order.move(index, index + 1)}
        >
          <ArrowRightIcon size={15} />
        </Button>
        <span className="ml-auto text-xs text-muted">
          {locked ? "已创建的商品不能再排图" : "拖动排序，自动保存"}
        </span>
      </div>
    </div>
  );
}

import { useState, type DragEvent } from "react";

import { moveItem, resolveImageDrop, type ImageDrag, type ImageTarget } from "@/utils/list";

const IMAGE_MIME = "application/x-temu-lister-image";

/** 缩略图之间按位置排序，商品大图另作首图落点。 */
export function useDragOrder(
  ids: number[],
  onReorder: (ids: number[], destination: number) => void,
  enabled = true,
) {
  const [drag, setDrag] = useState<ImageDrag | null>(null);
  const [over, setOver] = useState<ImageTarget | null>(null);
  const movable = enabled && ids.length > 1;

  const move = (from: number, to: number): void => {
    if (movable && from !== to) onReorder(moveItem(ids, from, to), to);
  };
  const reset = (): void => {
    setDrag(null);
    setOver(null);
  };
  const destination = (target: ImageTarget): number | null =>
    resolveImageDrop(ids, drag, target, movable);

  const targetProps = (target: ImageTarget) => ({
    onDragOver: (event: DragEvent) => {
      event.preventDefault();
      const valid = destination(target) !== null;
      event.dataTransfer.dropEffect = valid ? "move" : "none";
      setOver(valid ? target : null);
    },
    onDragLeave: (event: DragEvent) => {
      if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget))
        return;
      setOver((current) => (current === target ? null : current));
    },
    onDrop: (event: DragEvent) => {
      event.preventDefault();
      const to = destination(target);
      reset();
      if (
        drag &&
        to !== null &&
        event.dataTransfer.getData(IMAGE_MIME) === String(ids[drag.from])
      ) {
        move(drag.from, to);
      }
    },
  });

  const itemProps = (position: number) => ({
    ...targetProps(position),
    draggable: movable,
    onDragStart: (event: DragEvent) => {
      if (!movable) return event.preventDefault();
      event.dataTransfer.effectAllowed = "move";
      // 自定义类型避免在标题输入框中意外插入图片编号。
      event.dataTransfer.setData(IMAGE_MIME, String(ids[position]));
      setDrag({ ids, from: position });
      setOver(null);
    },
    onDragEnd: reset,
  });

  return {
    move,
    itemProps,
    coverProps: targetProps("cover"),
    canSetCover: destination("cover") !== null,
    isDragging: (position: number) => drag?.from === position,
    isTarget: (target: ImageTarget) => over === target && destination(target) !== null,
  };
}

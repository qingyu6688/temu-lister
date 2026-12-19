import { useState, type DragEvent } from "react";

import { moveItem } from "@/utils/list";

/** 图片列表的拖动排序，松手后把新的 id 顺序交给 onReorder。 */
export function useDragOrder(ids: number[], onReorder: (ids: number[]) => void, enabled = true) {
  const [from, setFrom] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);

  const move = (start: number, end: number) => {
    if (start !== end) onReorder(moveItem(ids, start, end));
  };
  const reset = () => {
    setFrom(null);
    setOver(null);
  };

  const itemProps = (position: number) => ({
    draggable: enabled,
    onDragStart: (event: DragEvent) => {
      event.dataTransfer.effectAllowed = "move";
      // 不写入数据时，部分 WebView 不会触发 drop
      event.dataTransfer.setData("text/plain", String(position));
      setFrom(position);
    },
    onDragOver: (event: DragEvent) => {
      if (from === null) return;
      event.preventDefault();
      setOver(position);
    },
    onDrop: (event: DragEvent) => {
      event.preventDefault();
      if (from !== null) move(from, position);
      reset();
    },
    onDragEnd: reset,
  });

  return {
    move,
    itemProps,
    isDragging: (position: number) => from === position,
    isTarget: (position: number) => over === position && from !== null && from !== position,
  };
}

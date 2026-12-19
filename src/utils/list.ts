/** 把 from 位置的元素移到 to 位置，返回新数组；越界时原样返回。 */
export function moveItem<T>(items: readonly T[], from: number, to: number): T[] {
  const next = [...items];
  if (from < 0 || from >= items.length || to < 0 || to >= items.length) return next;
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
}

export interface ImageDrag {
  ids: readonly number[];
  from: number;
}

export type ImageTarget = number | "cover";

/** 拖动期间切换商品、重导或排序后，旧的位置不再代表原图。 */
export function resolveImageDrop(
  ids: readonly number[],
  drag: ImageDrag | null,
  target: ImageTarget,
  enabled: boolean,
): number | null {
  if (!enabled || !drag || drag.ids.length !== ids.length) return null;
  const to = target === "cover" ? 0 : target;
  if (drag.from === to || ids[drag.from] === undefined || ids[to] === undefined) return null;
  return drag.ids.every((id, index) => id === ids[index]) ? to : null;
}

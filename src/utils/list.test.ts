import { describe, expect, it } from "vitest";

import { moveItem, resolveImageDrop } from "./list";

describe("moveItem", () => {
  it("前移、后移和设为首图", () => {
    expect(moveItem([1, 2, 3], 2, 0)).toEqual([3, 1, 2]);
    expect(moveItem([1, 2, 3], 0, 1)).toEqual([2, 1, 3]);
    expect(moveItem([1, 2, 3], 0, 2)).toEqual([2, 3, 1]);
  });

  it("越界时不改变顺序，也不修改原数组", () => {
    const source = [1, 2];
    expect(moveItem(source, 0, -1)).toEqual([1, 2]);
    expect(moveItem(source, -1, 0)).toEqual([1, 2]);
    expect(source).toEqual([1, 2]);
  });
});

describe("商品首图拖放", () => {
  const ids = [31, 52, 73, 94];
  const drag = { ids, from: 2 };

  it("放到左侧大图和放到第一格都将所拖图片置顶，其他图片相对顺序不变", () => {
    for (const target of ["cover", 0] as const) {
      const to = resolveImageDrop(ids, drag, target, true);
      expect(to).toBe(0);
      expect(to !== null && moveItem(ids, drag.from, to)).toEqual([73, 31, 52, 94]);
    }
  });

  it("缩略图之间仍能前移或后移", () => {
    expect(resolveImageDrop(ids, drag, 1, true)).toBe(1);
    expect(resolveImageDrop(ids, drag, 3, true)).toBe(3);
  });

  it("首图拖回大图、拖回原位或拖出范围都不应保存", () => {
    expect(resolveImageDrop(ids, { ids, from: 0 }, "cover", true)).toBeNull();
    for (const target of [2, -1, 4]) expect(resolveImageDrop(ids, drag, target, true)).toBeNull();
  });

  it("锁定、保存中或来自外部的拖动无效", () => {
    expect(resolveImageDrop(ids, drag, "cover", false)).toBeNull();
    expect(resolveImageDrop(ids, null, "cover", true)).toBeNull();
  });

  it("换款、增删和改序后不再接受旧拖动", () => {
    for (const current of [[9, 8, 7, 6], ids.slice(1), [...ids, 25], [52, 31, 73, 94]]) {
      expect(resolveImageDrop(current, drag, "cover", true)).toBeNull();
    }
  });
});

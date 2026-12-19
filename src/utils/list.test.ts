import { describe, expect, it } from "vitest";

import { moveItem } from "./list";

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

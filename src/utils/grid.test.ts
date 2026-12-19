import { describe, expect, it } from "vitest";

import { getGridLayout } from "./grid";

describe("getGridLayout", () => {
  it("刚好放得下时不少排一张", () => {
    expect(getGridLayout(160 * 4 + 14 * 3).columns).toBe(4);
    expect(getGridLayout(160 * 4 + 14 * 3 - 1).columns).toBe(3);
  });

  it("宽度不足一张时仍显示一列", () => {
    expect(getGridLayout(100)).toEqual({ columns: 1, rowHeight: 100 + 124 + 14 });
  });
});

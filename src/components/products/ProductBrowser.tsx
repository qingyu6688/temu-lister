import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useRef, type KeyboardEvent } from "react";

import { useElementWidth } from "@/hooks/useElementWidth";
import { useProductStore } from "@/stores/products";
import { cn } from "@/utils/cn";
import { CARD_GAP, getGridLayout, type GridLayout } from "@/utils/grid";

import { LIST_COLUMNS, ProductCard, ProductRow } from "./ProductItem";

const LIST_LAYOUT: GridLayout = { columns: 1, rowHeight: 72 };
const OVERSCAN = 3;

export function ProductBrowser() {
  const { items, checked, detail, drafts, view, open, toggle } = useProductStore();
  const scroller = useRef<HTMLDivElement>(null);
  const width = useElementWidth(scroller);
  const isGrid = view === "grid";
  const { columns, rowHeight } = isGrid ? getGridLayout(width) : LIST_LAYOUT;

  // eslint-disable-next-line react-hooks/incompatible-library -- 本组件没有依赖记忆化，滚动更新正常
  const virtualizer = useVirtualizer({
    count: width > 0 ? Math.ceil(items.length / columns) : 0,
    getScrollElement: () => scroller.current,
    estimateSize: () => rowHeight,
    overscan: OVERSCAN,
  });

  // 行高随窗口宽度和视图变化，缓存的尺寸要作废
  useEffect(() => virtualizer.measure(), [virtualizer, rowHeight]);

  const activeIndex = items.findIndex((item) => item.id === detail?.id);

  const handleKeyDown = (event: KeyboardEvent) => {
    if (event.target !== scroller.current) return;
    const steps: Record<string, number> = {
      ArrowDown: columns,
      ArrowUp: -columns,
      ArrowRight: 1,
      ArrowLeft: -1,
    };
    const step = steps[event.key];
    if (step !== undefined) {
      event.preventDefault();
      const next = activeIndex < 0 ? 0 : activeIndex + step;
      const target = items[next];
      if (!target) return;
      void open(target.id);
      virtualizer.scrollToIndex(Math.floor(next / columns));
    } else if (event.key === " " && detail && activeIndex >= 0) {
      event.preventDefault();
      toggle(detail.id);
    }
  };

  const Item = isGrid ? ProductCard : ProductRow;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {!isGrid && (
        <div
          className={cn(
            LIST_COLUMNS,
            "h-8 shrink-0 border-y border-line bg-sunken pr-9 pl-4 text-xs text-muted",
          )}
        >
          <span />
          <span>商品</span>
          <span>商品图</span>
          <span>状态</span>
        </div>
      )}
      <div
        ref={scroller}
        tabIndex={0}
        aria-label="商品列表，用方向键切换，空格勾选"
        onKeyDown={handleKeyDown}
        className={cn(
          "min-h-0 flex-1 overflow-y-auto px-4 [scrollbar-gutter:stable] focus-visible:-outline-offset-2",
          isGrid && "py-3",
        )}
      >
        <div className="relative" style={{ height: virtualizer.getTotalSize() }}>
          {virtualizer.getVirtualItems().map((row) => (
            <div
              key={row.key}
              className="absolute inset-x-0 top-0 grid"
              style={{
                height: rowHeight - (isGrid ? CARD_GAP : 0),
                transform: `translateY(${row.start}px)`,
                gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
                columnGap: CARD_GAP,
              }}
            >
              {items.slice(row.index * columns, (row.index + 1) * columns).map((item) => (
                <Item
                  key={item.id}
                  item={item}
                  active={detail?.id === item.id}
                  checked={checked.has(item.id)}
                  unsaved={item.id in drafts}
                  onOpen={() => void open(item.id)}
                  onToggle={() => toggle(item.id)}
                />
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

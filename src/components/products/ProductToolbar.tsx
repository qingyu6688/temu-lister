import {
  ArrowsClockwiseIcon,
  CaretDownIcon,
  ListBulletsIcon,
  SquaresFourIcon,
} from "@phosphor-icons/react";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Menu, MenuRadioGroup, MenuRadioItem } from "@/components/ui/Menu";
import { useStatusLabel } from "@/hooks/useStatusLabel";
import { selectCheckedVisible, useProductStore, type ProductView } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import type { ProductFilter, ProductStatus } from "@/types";
import { cn } from "@/utils/cn";
import { STATUS_GROUPS } from "@/utils/status";

const VIEWS = [
  { value: "grid", label: "大图", icon: SquaresFourIcon },
  { value: "list", label: "列表", icon: ListBulletsIcon },
] as const satisfies { value: ProductView; label: string; icon: unknown }[];

/** 准备阶段的状态最常用，直接平铺；后面几个阶段收进菜单。 */
const [PREPARING, ...LATER_GROUPS] = STATUS_GROUPS;

export function ProductToolbar() {
  const {
    items,
    status,
    counts,
    checked,
    view,
    setFilter,
    setView,
    checkAll,
    clearVisible,
    loading,
    loadError,
  } = useProductStore();
  const { syncing, sync, queue, queueError } = usePublishStore();
  const labelOf = useStatusLabel();
  const checkedCount = selectCheckedVisible(items, checked).length;
  const allChecked = checkedCount > 0 && checkedCount === items.length;
  const select = (value: ProductFilter) => setFilter({ status: value });

  return (
    <div className="shrink-0 px-4 pt-1">
      <div
        role="group"
        aria-label="按状态筛选"
        className="flex flex-wrap gap-x-1 border-b border-line"
      >
        <Tab active={status === ""} count={counts.total} onClick={() => select("")}>
          全部
        </Tab>
        {PREPARING?.statuses.map((value) => (
          <Tab
            key={value}
            active={status === value}
            count={counts.byStatus[value]}
            onClick={() => select(value)}
          >
            {labelOf(value)}
          </Tab>
        ))}
        {(!!counts.reviewPending || status === "material_pending") && (
          <Tab
            active={status === "material_pending"}
            count={counts.reviewPending ?? 0}
            onClick={() => select("material_pending")}
          >
            素材待核对
          </Tab>
        )}
        {LATER_GROUPS.map((group) => {
          const current = group.statuses.find((value) => value === status);
          const total = group.statuses.reduce((sum, value) => sum + counts.byStatus[value], 0);
          return (
            <Menu
              key={group.label}
              trigger={
                <Tab
                  active={current !== undefined}
                  count={current ? counts.byStatus[current] : total}
                >
                  {current ? labelOf(current) : group.label}
                  <CaretDownIcon size={11} />
                </Tab>
              }
            >
              <MenuRadioGroup value={status} onChange={(value) => select(value as ProductStatus)}>
                {group.statuses.map((value) => (
                  <MenuRadioItem key={value} value={value} count={counts.byStatus[value]}>
                    {labelOf(value)}
                  </MenuRadioItem>
                ))}
              </MenuRadioGroup>
            </Menu>
          );
        })}
      </div>
      <div className="flex h-11 items-center gap-2">
        <fieldset
          className="grid w-10 place-items-center disabled:opacity-50"
          disabled={loading || !!loadError || !items.length}
        >
          <Checkbox
            checked={allChecked || (checkedCount > 0 && "indeterminate")}
            onChange={allChecked ? clearVisible : checkAll}
            label="全选当前结果"
          />
        </fieldset>
        <span className="text-muted">
          {loading ? "正在读取" : loadError ? "读取失败" : `全选当前 ${items.length} 款`}
        </span>
        <Button
          variant="ghost"
          className="ml-auto"
          disabled={syncing || queue?.running || !!queueError}
          title="读取妙手发布记录，更新已提交商品的状态"
          onClick={() => void sync()}
        >
          <ArrowsClockwiseIcon size={15} className={cn(syncing && "animate-spin")} />
          {syncing ? "正在回查" : "回查发布结果"}
        </Button>
        <div role="radiogroup" aria-label="显示方式" className="flex rounded-lg bg-canvas p-0.5">
          {VIEWS.map(({ value, label, icon: ViewIcon }) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={view === value}
              onClick={() => setView(value)}
              className={cn(
                "flex h-7 items-center gap-1 rounded-md px-2.5 transition",
                view === value
                  ? "bg-white font-medium text-accent shadow-sm"
                  : "text-muted hover:text-ink",
              )}
            >
              <ViewIcon size={15} />
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

interface TabProps extends ComponentProps<"button"> {
  active: boolean;
  count: number;
}

function Tab({ active, count, children, ...props }: TabProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={cn(
        "relative flex h-10 items-center gap-1 rounded-t-lg px-2 whitespace-nowrap transition",
        active
          ? "font-semibold text-accent after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-accent"
          : "text-body hover:text-accent",
      )}
      {...props}
    >
      {children}
      <span className={cn("text-xs font-normal", !active && "text-muted")}>{count}</span>
    </button>
  );
}

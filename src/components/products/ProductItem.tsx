import { StatusTag } from "@/components/StatusTag";
import { Thumb } from "@/components/Thumb";
import { Checkbox } from "@/components/ui/Checkbox";
import type { ProductSummary } from "@/types";
import { cn } from "@/utils/cn";

export const LIST_COLUMNS = "grid grid-cols-[40px_minmax(0,1fr)_64px_136px] items-center";

interface ProductItemProps {
  item: ProductSummary;
  active: boolean;
  checked: boolean;
  unsaved: boolean;
  onOpen: () => void;
  onToggle: () => void;
}

function describeIssues({ issues, reviewPending }: ProductSummary) {
  if (reviewPending) return "素材待核对";
  return issues.length > 1 ? `${issues[0]} 等 ${issues.length} 项` : issues[0];
}

function ItemTitle({ title, className }: { title: string; className: string }) {
  return (
    <span className={cn(className, title ? "font-medium text-ink" : "text-muted")}>
      {title || "还没有标题"}
    </span>
  );
}

export function ProductCard({
  item,
  active,
  checked,
  unsaved,
  onOpen,
  onToggle,
}: ProductItemProps) {
  return (
    <article
      aria-current={active}
      onClick={onOpen}
      className={cn(
        "group flex min-w-0 cursor-default flex-col overflow-hidden rounded-xl bg-white ring-1 ring-line transition-shadow hover:shadow-card",
        active && "ring-2 ring-accent",
      )}
    >
      <div className="relative">
        <Thumb
          kind="product"
          id={item.coverImageId}
          size="large"
          alt=""
          className="aspect-square w-full"
        />
        <span className="absolute top-2 left-2 grid size-7 place-items-center rounded-lg bg-white/75 shadow-card">
          <Checkbox checked={checked} onChange={onToggle} label={`勾选 ${item.folderName}`} />
        </span>
        <span className="absolute right-2 bottom-2 rounded-md bg-white/80 px-1.5 text-xs leading-5 font-medium text-ink">
          {item.imageCount} 图
        </span>
      </div>
      <div className="flex h-[124px] flex-col px-3 pt-2.5 pb-3">
        <ItemTitle title={item.title} className="line-clamp-2 leading-5" />
        <span className="mt-1 truncate text-xs text-muted">
          {item.folderName}，{item.sku}
        </span>
        <span className="mt-auto flex min-w-0 items-center gap-1.5 text-xs">
          <StatusTag status={item.status} />
          <span className="truncate text-muted" title={item.issues.join("\n")}>
            {unsaved ? "有未保存的修改" : describeIssues(item)}
          </span>
        </span>
      </div>
    </article>
  );
}

export function ProductRow({ item, active, checked, unsaved, onOpen, onToggle }: ProductItemProps) {
  return (
    <article
      aria-current={active}
      onClick={onOpen}
      className={cn(
        LIST_COLUMNS,
        "h-full cursor-default border-b border-line pr-3 transition-colors",
        active ? "bg-accent-soft shadow-[inset_3px_0_0_var(--color-accent)]" : "hover:bg-sunken",
      )}
    >
      <span className="grid place-items-center">
        <Checkbox checked={checked} onChange={onToggle} label={`勾选 ${item.folderName}`} />
      </span>
      <span className="flex min-w-0 items-center gap-3 pr-4">
        <Thumb kind="product" id={item.coverImageId} alt="" className="size-13 rounded-lg" />
        <span className="min-w-0">
          <ItemTitle title={item.title} className="block truncate text-sm" />
          <span data-selectable className="mt-1 block truncate text-xs text-muted" title={item.sku}>
            {item.sku && <>{item.sku} · </>}
            {item.folderName}
            {item.collectBoxId && `，采集箱 ${item.collectBoxId}`}
          </span>
        </span>
      </span>
      <span>{item.imageCount}</span>
      <span className="min-w-0 text-xs">
        <StatusTag status={item.status} />
        <span className="mt-0.5 block truncate text-muted" title={item.issues.join("\n")}>
          {unsaved ? "有未保存的修改" : describeIssues(item)}
        </span>
      </span>
    </article>
  );
}

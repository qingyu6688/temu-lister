import { CheckIcon } from "@phosphor-icons/react";
import { DropdownMenu as Primitive } from "radix-ui";
import type { ReactNode } from "react";

const ITEM =
  "relative flex h-8 items-center rounded-lg px-2.5 text-ink outline-none data-disabled:opacity-45 data-highlighted:bg-accent-soft data-highlighted:text-accent";

interface MenuProps {
  trigger: ReactNode;
  children: ReactNode;
  align?: "start" | "end";
}

export function Menu({ trigger, children, align = "start" }: MenuProps) {
  return (
    <Primitive.Root>
      <Primitive.Trigger asChild>{trigger}</Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          align={align}
          sideOffset={5}
          collisionPadding={8}
          className="z-overlay max-h-(--radix-dropdown-menu-content-available-height) min-w-44 animate-pop overflow-y-auto panel-overlay rounded-xl p-1.5"
        >
          {children}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

interface MenuItemProps {
  children: ReactNode;
  disabled?: boolean;
  onSelect: () => void;
}

export function MenuItem({ children, disabled, onSelect }: MenuItemProps) {
  return (
    <Primitive.Item className={ITEM} disabled={disabled} onSelect={onSelect}>
      {children}
    </Primitive.Item>
  );
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return (
    <Primitive.Label className="px-2.5 pt-2 pb-1 text-xs text-muted">{children}</Primitive.Label>
  );
}

interface MenuRadioGroupProps {
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}

export function MenuRadioGroup({ value, onChange, children }: MenuRadioGroupProps) {
  return (
    <Primitive.RadioGroup value={value} onValueChange={onChange}>
      {children}
    </Primitive.RadioGroup>
  );
}

interface MenuRadioItemProps {
  value: string;
  count: number;
  children: ReactNode;
}

export function MenuRadioItem({ value, count, children }: MenuRadioItemProps) {
  return (
    <Primitive.RadioItem value={value} className={`${ITEM} pl-7`}>
      <Primitive.ItemIndicator className="absolute left-2">
        <CheckIcon size={13} weight="bold" />
      </Primitive.ItemIndicator>
      {children}
      <span className="ml-auto pl-6 text-muted">{count}</span>
    </Primitive.RadioItem>
  );
}

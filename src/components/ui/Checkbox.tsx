import { CheckIcon, MinusIcon } from "@phosphor-icons/react";
import { Checkbox as Primitive } from "radix-ui";

interface CheckboxProps {
  checked: boolean | "indeterminate";
  onChange: () => void;
  label: string;
}

export function Checkbox({ checked, onChange, label }: CheckboxProps) {
  return (
    <Primitive.Root
      checked={checked}
      onCheckedChange={onChange}
      onClick={(event) => event.stopPropagation()}
      aria-label={label}
      className="relative grid size-4 place-items-center rounded-sm border border-muted/70 bg-white text-white transition before:absolute before:-inset-2 hover:border-ink data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=indeterminate]:border-accent data-[state=indeterminate]:bg-accent"
    >
      <Primitive.Indicator>
        {checked === "indeterminate" ? (
          <MinusIcon size={11} weight="bold" />
        ) : (
          <CheckIcon size={11} weight="bold" />
        )}
      </Primitive.Indicator>
    </Primitive.Root>
  );
}

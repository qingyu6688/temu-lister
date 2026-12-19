import type { ComponentProps } from "react";

import { cn } from "@/utils/cn";

const VARIANTS = {
  primary: "bg-accent text-white hover:bg-accent/90",
  secondary: "border border-line-strong bg-white text-ink hover:border-accent hover:text-accent",
  ghost: "text-body hover:bg-accent-soft hover:text-accent",
  danger: "bg-danger text-white hover:brightness-110",
};

interface ButtonProps extends ComponentProps<"button"> {
  variant?: keyof typeof VARIANTS;
  /** 只放图标的方形按钮，必须同时传 aria-label */
  square?: boolean;
}

export function Button({ variant = "secondary", square, className, ...props }: ButtonProps) {
  return (
    <button
      type="button"
      className={cn(
        "inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition active:translate-y-px",
        "disabled:pointer-events-none disabled:opacity-45",
        square ? "w-8" : "px-3.5",
        VARIANTS[variant],
        className,
      )}
      {...props}
    />
  );
}

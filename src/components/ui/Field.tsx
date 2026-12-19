import { useId, type ComponentProps, type ReactNode } from "react";

import { cn } from "@/utils/cn";

const CONTROL =
  "w-full rounded-xl border border-line-strong bg-white/75 px-2.5 text-ink transition placeholder:text-muted/80 hover:border-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20";

export function TextInput({ className, ...props }: ComponentProps<"input">) {
  return <input spellCheck={false} className={cn(CONTROL, "h-8", className)} {...props} />;
}

export function TextArea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea className={cn(CONTROL, "resize-none py-2 leading-5", className)} {...props} />;
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(CONTROL, "h-8 pr-1", className)} {...props} />;
}

interface FieldProps {
  label: string;
  hint?: ReactNode;
  children: (id: string) => ReactNode;
}

export function Field({ label, hint, children }: FieldProps) {
  const id = useId();
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="font-medium text-ink">
          {label}
        </label>
        {hint && <span className="text-xs text-muted">{hint}</span>}
      </div>
      {children(id)}
    </div>
  );
}

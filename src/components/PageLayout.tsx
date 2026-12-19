import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  description: string;
  children?: ReactNode;
}

/** 右侧预留搜索框或操作按钮的位置。 */
export function PageHeader({ title, description, children }: PageHeaderProps) {
  return (
    <header className="flex h-16 shrink-0 items-center gap-6">
      <div className="min-w-0 shrink-0 text-ink">
        <h1 className="text-xl leading-7 font-semibold tracking-tight">{title}</h1>
        <p className="truncate text-xs text-muted">{description}</p>
      </div>
      {children}
    </header>
  );
}

interface PageLayoutProps {
  title: string;
  description: string;
  actions?: ReactNode;
  children: ReactNode;
}

export function PageLayout({ title, description, actions, children }: PageLayoutProps) {
  return (
    <div className="flex h-full flex-col">
      <PageHeader title={title} description={description}>
        {actions && <div className="ml-auto flex shrink-0 gap-2">{actions}</div>}
      </PageHeader>
      <div className="min-h-0 flex-1 overflow-y-auto panel rounded-xl p-5">{children}</div>
    </div>
  );
}

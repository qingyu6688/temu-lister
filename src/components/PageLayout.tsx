import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  description: string;
  children?: ReactNode;
}

/** 直接放在渐变背景上的页头，右侧放搜索框或操作按钮。 */
export function PageHeader({ title, description, children }: PageHeaderProps) {
  return (
    <header className="flex h-18 shrink-0 items-center gap-6">
      <div className="min-w-0 text-on-brand">
        <h1 className="text-xl leading-7 font-semibold tracking-tight">{title}</h1>
        <p className="truncate text-xs">{description}</p>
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
      <div className="min-h-0 flex-1 overflow-y-auto glass rounded-3xl p-6">{children}</div>
    </div>
  );
}

import {
  ClockCounterClockwiseIcon,
  PlugsConnectedIcon,
  StackIcon,
  TagIcon,
  type Icon,
} from "@phosphor-icons/react";
import { NavLink, Outlet } from "react-router";

import { Logo } from "@/components/Logo";
import { QueueBar } from "@/components/publish/QueueBar";
import { Toaster } from "@/components/ui/Toaster";
import { cn } from "@/utils/cn";

const PAGES: { to: string; label: string; icon: Icon }[] = [
  { to: "/", label: "商品", icon: TagIcon },
  { to: "/templates", label: "发布模板", icon: StackIcon },
  { to: "/connection", label: "连接设置", icon: PlugsConnectedIcon },
  { to: "/records", label: "任务记录", icon: ClockCounterClockwiseIcon },
];

export function App() {
  return (
    <div className="flex h-full flex-col bg-canvas">
      <nav
        aria-label="主导航"
        className="flex h-14 shrink-0 items-center gap-1 border-b border-line bg-white px-5"
      >
        <span className="mr-5 flex items-center gap-2 border-r border-line pr-6 text-[17px] font-semibold text-ink">
          <Logo className="size-9" />
          上架台
        </span>
        {PAGES.map(({ to, label, icon: PageIcon }) => (
          <NavLink
            key={to}
            to={to}
            end
            className={({ isActive }) =>
              cn(
                "flex h-9 items-center justify-center gap-2 rounded-lg px-4 text-sm transition-colors",
                isActive
                  ? "bg-accent-soft font-semibold text-accent"
                  : "hover:bg-sunken hover:text-ink",
              )
            }
          >
            {({ isActive }) => (
              <>
                <PageIcon size={18} weight={isActive ? "fill" : "regular"} />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <main className="min-h-0 min-w-0 flex-1 px-4 pb-4">
        <Outlet />
      </main>
      <QueueBar />
      <Toaster />
    </div>
  );
}

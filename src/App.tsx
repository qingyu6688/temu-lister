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
    <div className="grid h-full grid-cols-[96px_minmax(0,1fr)] gap-4">
      <nav
        aria-label="主导航"
        className="glass my-3 ml-3 flex flex-col items-center gap-1.5 rounded-3xl px-1.5 pt-4 text-on-brand"
      >
        <span className="mb-5 flex flex-col items-center gap-1 text-sm font-semibold">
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
                "flex h-16 w-full flex-col items-center justify-center gap-1 rounded-2xl text-xs transition",
                isActive
                  ? "bg-white/85 font-semibold text-accent shadow-card"
                  : "hover:bg-white/45",
              )
            }
          >
            {({ isActive }) => (
              <>
                <PageIcon size={23} weight={isActive ? "fill" : "regular"} />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <main className="min-h-0 min-w-0 pr-3 pb-3">
        <Outlet />
      </main>
      <QueueBar />
      <Toaster />
    </div>
  );
}

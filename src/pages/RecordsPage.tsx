import { ArrowsClockwiseIcon, FolderOpenIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { exportPublishTasks } from "@/api/publish";
import { canPickFiles, getAppInfo, listEvents, openDataDir, pickSavePath } from "@/api/system";
import { PageLayout } from "@/components/PageLayout";
import { PublishTaskTable } from "@/components/publish/PublishTaskTable";
import { Button } from "@/components/ui/Button";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { AppInfo, EventItem } from "@/types";
import { cn } from "@/utils/cn";

/** 时间格式为 2026-12-19T12:36:38，前 10 位是日期，第 12 位起是时间。 */
const DATE_LENGTH = 10;
const TIME_START = 11;

function groupByDay(events: EventItem[]): [string, EventItem[]][] {
  const groups = new Map<string, EventItem[]>();
  for (const event of events) {
    const day = event.createdAt.slice(0, DATE_LENGTH);
    groups.set(day, [...(groups.get(day) ?? []), event]);
  }
  return [...groups];
}

type RecordTab = "tasks" | "events";

const TABS: { value: RecordTab; label: string }[] = [
  { value: "tasks", label: "发布任务" },
  { value: "events", label: "操作记录" },
];

export function RecordsPage() {
  const { syncing, sync } = usePublishStore();
  const [tab, setTab] = useState<RecordTab>("tasks");
  const [info, setInfo] = useState<AppInfo | null>(null);

  useEffect(() => {
    getAppInfo().then(setInfo, showError);
  }, []);

  const exportTasks = async () => {
    try {
      const path = canPickFiles ? await pickSavePath("发布结果.csv", "csv") : "";
      if (path === null) return;
      showInfo(`已导出到 ${(await exportPublishTasks(path)).path}`);
    } catch (error) {
      showError(error);
    }
  };

  return (
    <PageLayout
      title="任务记录"
      description={info ? `数据保存在 ${info.dataDir}` : "本机的发布任务和操作记录"}
      actions={
        <Button variant="onBrand" onClick={() => void openDataDir().catch(showError)}>
          <FolderOpenIcon size={15} />
          打开数据目录
        </Button>
      }
    >
      <div className="mb-4 flex items-center gap-2">
        <div role="tablist" aria-label="记录类型" className="flex rounded-lg bg-canvas p-0.5">
          {TABS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={tab === value}
              onClick={() => setTab(value)}
              className={cn(
                "h-7 rounded-md px-3.5 transition",
                tab === value
                  ? "bg-white/90 font-medium text-accent shadow-sm"
                  : "text-muted hover:text-ink",
              )}
            >
              {label}
            </button>
          ))}
        </div>
        {tab === "tasks" && (
          <div className="ml-auto flex gap-2">
            <Button onClick={() => void exportTasks()}>导出 CSV</Button>
            <Button variant="primary" disabled={syncing} onClick={() => void sync()}>
              <ArrowsClockwiseIcon size={15} className={cn(syncing && "animate-spin")} />
              {syncing ? "正在同步" : "同步妙手发布记录"}
            </Button>
          </div>
        )}
      </div>
      {tab === "tasks" ? <PublishTaskTable /> : <EventList />}
    </PageLayout>
  );
}

function EventList() {
  const [events, setEvents] = useState<EventItem[] | null>(null);

  useEffect(() => {
    listEvents().then(setEvents, showError);
  }, []);

  return (
    <>
      {events?.length === 0 && (
        <p className="rounded-lg bg-canvas px-5 py-8 text-center text-muted">
          还没有记录。导入或修改商品后会显示在这里。
        </p>
      )}
      <div data-selectable className="space-y-6">
        {groupByDay(events ?? []).map(([day, items]) => (
          <section key={day} className="grid grid-cols-[112px_minmax(0,1fr)]">
            <h2 className="pt-2.5 font-semibold text-ink">{day}</h2>
            <ol className="divide-y divide-line">
              {items.map((event) => (
                <li key={event.id} className="grid grid-cols-[72px_minmax(0,1fr)] py-2.5">
                  <time dateTime={event.createdAt} className="text-muted">
                    {event.createdAt.slice(TIME_START)}
                  </time>
                  <span className={cn("break-all", event.level === "warning" && "text-attention")}>
                    {event.folderName && (
                      <span className="mr-2 font-medium text-ink">{event.folderName}</span>
                    )}
                    {event.message}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </>
  );
}

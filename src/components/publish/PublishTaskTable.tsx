import { CaretDownIcon, MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";

import { listPublishTasks, openTaskEditor, releaseTask } from "@/api/publish";
import { StatusTag } from "@/components/StatusTag";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { TextInput } from "@/components/ui/Field";
import { useProductStore } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { PublishTask } from "@/types";
import { cn } from "@/utils/cn";
import { messageOf } from "@/utils/errors";
import { canReleaseTask, filterTasks, TASK_FILTERS, type TaskFilter } from "@/utils/tasks";

const ROUTE_LABELS: Record<PublishTask["route"], string> = {
  direct: "本机新款直发",
  collect_box: "本机采集箱",
  synced: "妙手同步",
};

export function PublishTaskTable() {
  const { revision, queue, syncing, queueError } = usePublishStore();
  const [tasks, setTasks] = useState<PublishTask[] | null>(null);
  const [releaseId, setReleaseId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [filter, setFilter] = useState<TaskFilter>("all");
  const [query, setQuery] = useState("");
  const { rows, counts } = useMemo(
    () => filterTasks(tasks ?? [], query, filter),
    [tasks, query, filter],
  );
  const locked = busy || syncing || !!queue?.running || !!queueError;
  const releasing = tasks?.find((task) => task.id === releaseId && canReleaseTask(task));

  useEffect(() => {
    let active = true;
    listPublishTasks().then(
      (result) => {
        if (!active) return;
        setTasks(result);
        setError("");
      },
      (reason: unknown) => {
        if (active) setError(messageOf(reason));
      },
    );
    return () => {
      active = false;
    };
  }, [revision, refresh]);

  const confirmRelease = async (): Promise<void> => {
    if (!releasing || locked) return;
    setBusy(true);
    try {
      await releaseTask(releasing.id);
      setTasks(null);
      setRefresh((value) => value + 1);
      await useProductStore.getState().reload();
      showInfo("已解除锁定，可以重新发布");
    } catch (reason) {
      showError(reason);
      setRefresh((value) => value + 1);
    } finally {
      setReleaseId(null);
      setBusy(false);
    }
  };

  if (error)
    return (
      <div role="alert" className="flex items-center gap-3 text-danger">
        {error}
        <Button onClick={() => setRefresh((value) => value + 1)}>重试</Button>
      </div>
    );
  if (!tasks) return <p className="py-8 text-center text-muted">正在读取发布任务…</p>;
  if (!tasks.length)
    return (
      <p className="rounded-lg bg-canvas px-5 py-8 text-center text-muted">
        还没有发布任务。同步妙手发布记录或在商品页提交后，任务会显示在这里。
      </p>
    );

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <div role="group" aria-label="筛选发布任务" className="flex flex-wrap gap-1">
          {TASK_FILTERS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
              className={cn(
                "rounded-lg px-2.5 py-1.5",
                filter === value
                  ? "bg-accent-soft font-medium text-accent"
                  : "text-body hover:bg-canvas",
              )}
            >
              {label} <span className="ml-1 text-xs">{counts[value]}</span>
            </button>
          ))}
        </div>
        <label className="relative ml-auto w-64">
          <MagnifyingGlassIcon
            size={16}
            className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted"
          />
          <TextInput
            type="search"
            aria-label="搜索发布任务"
            placeholder="搜索标题、货号、店铺或编号"
            className="pl-8"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
      </div>
      {rows.length === 0 ? (
        <div className="flex items-center justify-center gap-3 rounded-lg bg-canvas py-8 text-muted">
          没有符合条件的任务
          <Button
            onClick={() => {
              setQuery("");
              setFilter("all");
            }}
          >
            清除筛选
          </Button>
        </div>
      ) : (
        <table className="w-full table-fixed text-left">
          <thead className="sticky top-0 z-10 bg-white text-xs text-muted">
            <tr className="bg-canvas [&_th]:py-2.5 [&_th]:font-medium">
              <th className="rounded-l-lg pl-3">商品 / 货号</th>
              <th className="w-[15%]">店铺 / 站点</th>
              <th className="w-26">状态</th>
              <th className="w-[24%]">说明</th>
              <th className="w-26">更新时间</th>
              <th className="w-20 rounded-r-lg" aria-label="任务详情" />
            </tr>
          </thead>
          <tbody>
            {rows.map((task) => (
              <TaskRow key={task.id} task={task} locked={locked} onRelease={setReleaseId} />
            ))}
          </tbody>
        </table>
      )}
      <Dialog
        open={!!releasing}
        onClose={() => !busy && setReleaseId(null)}
        title="确认这款没有提交成功？"
        description="请先核对妙手发布记录和采集箱。若实际已提交，解除锁定后重发会产生重复商品。"
        footer={
          <>
            <Button variant="ghost" disabled={busy} onClick={() => setReleaseId(null)}>
              取消
            </Button>
            <Button variant="danger" disabled={locked} onClick={() => void confirmRelease()}>
              {busy ? "正在处理" : "确认没有提交，解除锁定"}
            </Button>
          </>
        }
      >
        {releasing && (
          <p className="break-words font-medium text-ink">
            {releasing.shopName} · {releasing.siteName} · {releasing.sku || releasing.title}
          </p>
        )}
      </Dialog>
    </>
  );
}

interface TaskRowProps {
  task: PublishTask;
  locked: boolean;
  onRelease: (id: number) => void;
}

function TaskRow({ task, locked, onRelease }: TaskRowProps) {
  const [expanded, setExpanded] = useState(false);
  const [day, time] = task.updatedAt.split("T");
  return (
    <>
      <tr
        className={cn(
          "border-b border-line [&_td]:py-3 [&_td]:pr-3",
          expanded ? "bg-canvas" : "hover:bg-canvas/60",
        )}
      >
        <td data-selectable className="pl-3">
          <p className="truncate font-medium text-ink" title={task.title}>
            {task.title || "没有标题"}
          </p>
          <p className="mt-1 truncate text-xs text-muted" title={task.sku}>
            {task.sku || "没有货号"} · {ROUTE_LABELS[task.route]}
          </p>
        </td>
        <td>
          <p className="truncate" title={task.shopName}>
            {task.shopName}
          </p>
          <p className="mt-1 truncate text-xs text-muted">{task.siteName}</p>
        </td>
        <td>
          <StatusTag status={task.status} />
        </td>
        <td data-selectable>
          <p className="line-clamp-2 break-all" title={task.message}>
            {task.message || "—"}
          </p>
        </td>
        <td className="text-xs leading-5 text-muted">
          <time dateTime={task.updatedAt}>
            {day}
            <br />
            {time}
          </time>
        </td>
        <td className="text-right">
          <Button
            variant="ghost"
            aria-expanded={expanded}
            onClick={() => setExpanded((value) => !value)}
            className="gap-1 px-2 text-accent"
          >
            {expanded ? "收起" : "详情"}
            <CaretDownIcon size={12} className={cn(expanded && "rotate-180")} />
          </Button>
        </td>
      </tr>
      {expanded && (
        <tr className="border-b border-line">
          <td colSpan={6} className="bg-canvas/50 px-4 py-4">
            <div data-selectable className="space-y-3 break-words">
              <p className="font-medium text-ink">{task.title || "没有标题"}</p>
              <dl className="grid grid-cols-3 gap-x-5 gap-y-3 text-body [&_dt]:mb-1 [&_dt]:text-xs [&_dt]:text-muted [&_dd]:break-all">
                <div>
                  <dt>货号</dt>
                  <dd>{task.sku || "未填写"}</dd>
                </div>
                <div>
                  <dt>店铺 / 站点</dt>
                  <dd>
                    {task.shopName} · {task.siteName}
                  </dd>
                </div>
                <div>
                  <dt>最近回查</dt>
                  <dd>{task.checkedAt?.replace("T", " ") || "尚未回查"}</dd>
                </div>
                <div>
                  <dt>妙手任务 ID</dt>
                  <dd>{task.remoteTaskId || "未返回"}</dd>
                </div>
                <div>
                  <dt>采集箱 ID</dt>
                  <dd>{task.collectBoxId || "未返回"}</dd>
                </div>
                <div>
                  <dt>平台商品 ID</dt>
                  <dd>{task.platformItemId || "未返回"}</dd>
                </div>
              </dl>
              <p className="whitespace-pre-wrap">{task.message || "暂无补充说明"}</p>
            </div>
            {(task.editUrl || canReleaseTask(task)) && (
              <div className="mt-3 flex gap-2">
                {task.editUrl && (
                  <Button onClick={() => void openTaskEditor(task.id).catch(showError)}>
                    去妙手看
                  </Button>
                )}
                {canReleaseTask(task) && (
                  <Button variant="ghost" disabled={locked} onClick={() => onRelease(task.id)}>
                    解除锁定
                  </Button>
                )}
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

import { useEffect, useState } from "react";

import { listPublishTasks, openTaskEditor, releaseTask } from "@/api/publish";
import { StatusTag } from "@/components/StatusTag";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { useProductStore } from "@/stores/products";
import { usePublishStore } from "@/stores/publish";
import { showError, showInfo } from "@/stores/toast";
import type { PublishTask } from "@/types";

const ROUTE_LABELS: Record<PublishTask["route"], string> = {
  direct: "本机新款直发",
  collect_box: "本机采集箱",
  synced: "妙手同步",
};

export function PublishTaskTable() {
  const revision = usePublishStore((state) => state.revision);
  const [tasks, setTasks] = useState<PublishTask[] | null>(null);
  const [releasing, setReleasing] = useState<PublishTask | null>(null);

  useEffect(() => {
    listPublishTasks().then(setTasks, showError);
  }, [revision]);

  const confirmRelease = async () => {
    if (!releasing) return;
    try {
      await releaseTask(releasing.id);
      setTasks(await listPublishTasks());
      await useProductStore.getState().reload();
      showInfo("已解除锁定，可以重新发布");
    } catch (error) {
      showError(error);
    } finally {
      setReleasing(null);
    }
  };

  if (tasks?.length === 0) {
    return (
      <p className="rounded-2xl bg-canvas px-5 py-8 text-center text-muted">
        还没有发布任务。在商品页勾选并发布，或同步妙手发布记录后会显示在这里。
      </p>
    );
  }

  return (
    <>
      <table className="w-full table-fixed text-left">
        <thead className="border-b border-line text-xs text-muted">
          <tr>
            <th className="py-2 font-normal">商品</th>
            <th className="w-32 font-normal">店铺和站点</th>
            <th className="w-28 font-normal">状态</th>
            <th className="w-56 font-normal">说明</th>
            <th className="w-36 font-normal">平台商品 ID</th>
            <th className="w-36 font-normal">更新时间</th>
            <th className="w-24 font-normal" aria-label="操作" />
          </tr>
        </thead>
        <tbody>
          {tasks?.map((task) => (
            <tr key={task.id} className="border-b border-line align-top">
              <td className="py-2.5 pr-4">
                <p data-selectable className="truncate font-medium text-ink" title={task.title}>
                  {task.title || "没有标题"}
                </p>
                <p data-selectable className="truncate text-xs text-muted">
                  {task.sku || "没有货号"}，{ROUTE_LABELS[task.route]}
                </p>
              </td>
              <td className="py-2.5 pr-3">
                <p className="truncate">{task.shopName}</p>
                <p className="text-xs text-muted">{task.siteName}</p>
              </td>
              <td className="py-2.5">
                <StatusTag status={task.status} />
              </td>
              <td data-selectable className="py-2.5 pr-4 break-words">
                {task.message || "无"}
              </td>
              <td data-selectable className="py-2.5 pr-3 break-all">
                {task.platformItemId || "还没有"}
              </td>
              <td className="py-2.5 text-muted">{task.updatedAt.replace("T", " ")}</td>
              <td className="py-2 text-right">
                {task.editUrl && (
                  <Button
                    variant="ghost"
                    onClick={() => void openTaskEditor(task.id).catch(showError)}
                  >
                    去妙手看
                  </Button>
                )}
                {task.status === "publish_unknown" && task.route !== "synced" && (
                  <Button variant="ghost" onClick={() => setReleasing(task)}>
                    解除锁定
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Dialog
        open={releasing !== null}
        onClose={() => setReleasing(null)}
        title="确认这款没有提交成功？"
        description="请先到妙手的发布记录和采集箱里看一眼。如果其实已经提交，解除后再次发布会产生重复商品。"
        footer={
          <>
            <Button variant="ghost" onClick={() => setReleasing(null)}>
              取消
            </Button>
            <Button variant="danger" onClick={() => void confirmRelease()}>
              确认没有提交，解除锁定
            </Button>
          </>
        }
      />
    </>
  );
}

import type {
  PublishPlan,
  PublishTask,
  PublishTemplate,
  QueueState,
  SyncResult,
  TemplateCheck,
  TemplateInput,
} from "@/types";
import type { PublishBatchDetail, PublishBatchSummary } from "@/types/publishBatch";

import { call } from "./client";

export const getTemplate = () => call<PublishTemplate | null>("template.get");
export const saveTemplate = (input: TemplateInput) =>
  call<PublishTemplate>("template.save", { ...input });

/** 在妙手空白表单里套用模板并检查必填项，不会保存任何内容。 */
export const checkTemplate = () => call<TemplateCheck>("template.check");

/** 只核对，不产生远程操作。 */
export const getPublishPlan = (ids: number[]) => call<PublishPlan>("publish.plan", { ids });

/** 提交真实发布任务，只能在用户确认后调用。 */
export const startPublish = (
  ids: number[],
  shopId: string,
  site: string,
  planToken?: string,
  resumeBatchId?: number,
): Promise<QueueState> =>
  call("publish.start", {
    ids,
    shopId,
    site,
    planToken,
    ...(resumeBatchId === undefined ? {} : { resumeBatchId }),
  });

export const listPublishBatches = (): Promise<PublishBatchSummary[]> => call("publish.batches");
export const getPublishBatch = (batchId: number): Promise<PublishBatchDetail> =>
  call("publish.batch", { batchId });
export const exportPublishBatch = (batchId: number, path: string): Promise<{ path: string }> =>
  call("publish.exportBatch", { batchId, path });

export const getQueue = () => call<QueueState>("publish.queue");
export const stopPublish = () => call<QueueState>("publish.stop");
export const syncPublishRecords = () => call<SyncResult>("publish.sync");
export const listPublishTasks = () => call<PublishTask[]>("publish.tasks");
export const releaseTask = (id: number) => call<null>("publish.release", { id });
export const openTaskEditor = (id: number) => call<unknown>("publish.openEditor", { id });
export const exportPublishTasks = (path: string) =>
  call<{ path: string }>("publish.export", { path });

export const openMiaoshouWindow = () => call<unknown>("browser.open");

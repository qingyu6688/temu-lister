import type { TitleEdit, TitleJob, TitlePlan, TitleReceipt } from "@/types/titleJobs";

import { call } from "./client";

/** 只核对本机商品和已保存的服务设置。 */
export const planTitles = (ids: number[]): Promise<TitlePlan> => call("titles.plan", { ids });

/** 只接受本地生成的 JPEG 数据，预览时不能让浏览器访问外部网址。 */
export async function getTitleCover(planId: string, id: number): Promise<string> {
  const source = await call<string>("titles.cover", { planId, id });
  if (!/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(source)) {
    throw new Error("无法读取首图预览，请返回并重新核对。");
  }
  return source;
}

/** 用户核对目标服务、首图和费用后才能调用。 */
export const startTitles = (planId: string, ids: number[]): Promise<TitleJob> =>
  call("titles.start", { planId, ids });

export const readTitles = (jobId: string): Promise<TitleJob> => call("titles.status", { jobId });
export const cancelTitles = (jobId: string): Promise<TitleJob> => call("titles.cancel", { jobId });

export const applyTitles = (jobId: string, items: TitleEdit[]): Promise<TitleReceipt> =>
  call("titles.apply", { jobId, items });

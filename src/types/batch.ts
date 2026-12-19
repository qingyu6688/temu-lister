import type { PreviewItem, PublishPlan } from "@/types";

export interface BatchResults {
  preview: PreviewItem[];
  plan: PublishPlan;
  export: { path: string };
}

export type BatchKind = keyof BatchResults;
export interface CheckStatus {
  jobId: string;
  kind: BatchKind;
  state: "running" | "cancelling" | "completed" | "cancelled" | "failed";
  phase: "checking" | "finishing" | "writing";
  total: number;
  done: number;
  issues: number;
}

export interface BatchReply<K extends BatchKind> extends CheckStatus {
  kind: K;
  error: string;
  result: BatchResults[K] | null;
}

export type PublishBatchState = "running" | "stopped" | "interrupted" | "completed";

export interface PublishBatchSummary {
  id: number;
  shopId: string;
  shopName: string;
  site: string;
  siteName: string;
  createdAt: string;
  updatedAt: string;
  state: PublishBatchState;
  total: number;
  pending: number;
  resumable: number;
  rounds: number;
}

export interface PublishRun {
  id: number;
  number: number;
  state: PublishBatchState;
  createdAt: string;
  finishedAt: string;
  total: number;
  started: number;
  note: string;
}

export interface PublishBatchItem {
  productId: number | null;
  folderName: string;
  title: string;
  sku: string;
  round: number | null;
  outcome: "pending" | "submitting" | "accepted" | "rejected" | "unknown" | "unsent" | "skipped";
  collectBoxId: string;
  message: string;
  resumable: boolean;
  reason: string;
  updatedAt: string;
}

export interface PublishBatchDetail extends PublishBatchSummary {
  runs: PublishRun[];
  items: PublishBatchItem[];
}

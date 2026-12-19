export interface TitleCandidate {
  id: number;
  folderName: string;
  coverImageId: number | null;
  reason: string;
}

export interface TitlePlan {
  planId: string;
  baseUrl: string;
  model: string;
  ready: boolean;
  maxLength: number;
  batchLimit: number;
  items: TitleCandidate[];
}

export interface TitleEdit {
  id: number;
  title: string;
}

export interface TitleResult extends TitleEdit {
  error: string;
}

export interface TitleJob {
  jobId: string;
  state: "running" | "cancelling" | "completed" | "cancelled" | "failed";
  total: number;
  done: number;
  error: string;
  items: TitleResult[];
}

export interface TitleReceipt {
  saved: number[];
  skipped: { id: number; reason: string }[];
}

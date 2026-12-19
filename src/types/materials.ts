export interface MaterialSize {
  width: number;
  height: number;
  sizeBytes: number;
}

export interface MaterialImage {
  name: string;
  kind: "added" | "removed" | "replaced" | "unchanged" | "unknown";
  before: MaterialSize | null;
  after: MaterialSize | null;
}

export interface MaterialHistory {
  version: number;
  createdAt: string;
  summary: string;
}

export interface MaterialReview {
  id: number;
  folderName: string;
  sku: string;
  title: string;
  nextTitle: string;
  manualTitle: boolean;
  fileTitle: string;
  token: string;
  legacy: boolean;
  protected: boolean;
  changed: boolean;
  canAccept: boolean;
  issues: string[];
  images: MaterialImage[];
  history: MaterialHistory[];
}

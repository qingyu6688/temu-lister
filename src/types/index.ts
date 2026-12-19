/** 与后端 validation.py 的 STATUS_LABELS 保持一致。 */
export type ProductStatus =
  | "pending_config"
  | "needs_fix"
  | "created"
  | "create_failed"
  | "create_unknown"
  | "submitting"
  | "submitted"
  | "processing"
  | "published"
  | "publish_failed"
  | "publish_unknown";

export type ProductFilter = ProductStatus | "material_pending" | "";

export interface ProductSummary {
  reviewPending?: boolean;
  id: number;
  title: string;
  folderName: string;
  sku: string;
  status: ProductStatus;
  collectBoxId: string;
  imageCount: number;
  coverImageId: number | null;
  canReorder: boolean;
  issues: string[];
  updatedAt: string;
}

export interface CoverDefaults {
  enabled: boolean;
  position: number;
}

export interface ImageItem {
  /** 本款有效图片的文件名自然序号，通用图不参与。 */
  sourcePosition?: number;
  id: number;
  path: string;
  fileName: string;
  width: number;
  height: number;
  sizeBytes: number;
}

export type SharedPlacement = "both" | "carousel" | "detail";

export interface SharedImageConfig {
  enabled: boolean;
  placement: SharedPlacement;
  images: ImageItem[];
}

export interface ProductDetail extends ProductSummary {
  folderPath: string;
  titleSource: "file" | "manual" | "none";
  images: ImageItem[];
}

export interface ProductCounts {
  reviewPending?: number;
  total: number;
  images: number;
  /** 是否已设置发布模板 */
  templateReady: boolean;
  byStatus: Record<ProductStatus, number>;
}

export interface ImportResult {
  pending?: number;
  created: number;
  updated: number;
  warnings: string[];
}

export type PreviewItem = Pick<
  ProductSummary,
  "id" | "title" | "folderName" | "sku" | "imageCount" | "coverImageId" | "issues"
>;

export interface ConnectionSettings {
  appKey: string;
  hasSecret: boolean;
}

export interface Shop {
  shopId: string;
  name: string;
  siteName: string;
  status: string;
  expiresAt: string;
}

export interface EventItem {
  id: number;
  level: "info" | "warning";
  message: string;
  folderName: string | null;
  createdAt: string;
}

export interface AppInfo {
  version: string;
  dataDir: string;
}

export interface SiteOption {
  site: string;
  name: string;
}

export interface MiaoshouOptions {
  shops: Shop[];
  sites: SiteOption[];
}

export interface TemplateInput {
  shopId: string;
  site: string;
  shopTemplate: string;
  productTemplate: string;
  skuTemplate: string;
  freightTemplate: string;
  warehouse: string;
  sizeChart: string;
  madeIn: string;
  /** 所有规格统一的库存，空字符串表示沿用 SKU 模板 */
  stock: string;
}

export interface TemplateCheck {
  /** 套用模板后仍然空着的必填项 */
  missing: string[];
  skuCount: number;
}

export interface PublishTemplate extends TemplateInput {
  shopName: string;
  siteName: string;
}

export type PublishRoute = "direct" | "collect_box";

export interface PublishPlanItem extends PreviewItem {
  collectBoxId?: string | null;
  route: PublishRoute;
  blockers: string[];
}

export interface PublishPlan {
  resumeBatchId?: number;
  planToken: string;
  template: PublishTemplate;
  items: PublishPlanItem[];
}

export interface QueueState {
  batchId?: number;
  running: boolean;
  stopping: boolean;
  total: number;
  done: number;
  accepted: number;
  rejected: number;
  unsent: number;
  unknown: number;
  skipped: number;
  current: string;
  note: string;
}

export interface PublishTask {
  id: number;
  productId: number | null;
  title: string;
  sku: string;
  shopName: string;
  siteName: string;
  route: PublishRoute | "synced";
  remoteTaskId: string;
  remoteStatus: string;
  canRelease: boolean;
  status: ProductStatus;
  platformItemId: string;
  collectBoxId: string;
  editUrl: string;
  message: string;
  checkedAt: string;
  updatedAt: string;
}

export interface SyncResult {
  total: number;
  updated: number;
  added: number;
  complete: boolean;
}

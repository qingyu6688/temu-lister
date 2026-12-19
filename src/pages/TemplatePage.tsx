import { ArrowLeftIcon, ArrowRightIcon, TrashIcon } from "@phosphor-icons/react";
import { useEffect, useState, type FormEvent } from "react";

import * as api from "@/api/images";
import { canPickFiles, pickFolder } from "@/api/system";
import { PageLayout } from "@/components/PageLayout";
import { TemplateForm } from "@/components/publish/TemplateForm";
import { Thumb } from "@/components/Thumb";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { TextInput } from "@/components/ui/Field";
import { useDragOrder } from "@/hooks/useDragOrder";
import { showError } from "@/stores/toast";
import type { SharedImageConfig, SharedPlacement } from "@/types";
import { cn } from "@/utils/cn";
import { CAROUSEL_MAX_IMAGES } from "@/utils/constants";

const PLACEMENTS: { value: SharedPlacement; label: string }[] = [
  { value: "both", label: "轮播图和详情图" },
  { value: "carousel", label: "仅轮播图" },
  { value: "detail", label: "仅详情图" },
];

type Run = (action: () => Promise<SharedImageConfig>) => Promise<void>;

export function TemplatePage() {
  const [config, setConfig] = useState<SharedImageConfig | null>(null);

  useEffect(() => {
    api.getSharedImages().then(setConfig, showError);
  }, []);

  const run: Run = async (action) => {
    try {
      setConfig(await action());
    } catch (error) {
      showError(error);
    }
  };

  return (
    <PageLayout title="发布模板" description="店铺模板和所有商品共用的设置。">
      <section className="mb-8 border-b border-line pb-7">
        <h2 className="text-[15px] font-semibold text-ink">妙手店铺模板</h2>
        <p className="mt-1 max-w-[46em] text-muted">
          类目、属性、规格和价格沿用妙手里保存的模板，名称要和妙手完全一致。每次发布一家店铺、一个站点。
        </p>
        <TemplateForm />
      </section>
      <section>
        <h2 className="text-[15px] font-semibold text-ink">固定通用图</h2>
        <p className="mt-1 max-w-[46em] text-muted">
          接在每款商品图后面，不会替换首图和 SKU 主图。轮播图合计最多 {CAROUSEL_MAX_IMAGES}{" "}
          张，超出的商品会标为需修正。新款直发时详情图沿用模板里的描述，通用图只加到轮播图。
        </p>
        {config && <SharedImageEditor config={config} run={run} />}
      </section>
    </PageLayout>
  );
}

function SharedImageEditor({ config, run }: { config: SharedImageConfig; run: Run }) {
  const { enabled, placement, images } = config;
  const [path, setPath] = useState("");

  const load = async (folder: string) => {
    await run(() => api.loadSharedFolder(folder));
    setPath("");
  };
  const browse = async () => {
    const folder = await pickFolder("选择通用图文件夹").catch(showError);
    if (folder) await load(folder);
  };
  const submitPath = (event: FormEvent) => {
    event.preventDefault();
    void load(path);
  };
  const configure = (next: Partial<Pick<SharedImageConfig, "enabled" | "placement">>) =>
    void run(() => api.configureSharedImages(next.enabled ?? enabled, next.placement ?? placement));

  return (
    <>
      <div className="mt-4 flex items-center gap-5">
        <label className="flex items-center gap-2 text-ink">
          <Checkbox
            checked={enabled}
            onChange={() => configure({ enabled: !enabled })}
            label="启用通用图"
          />
          <span aria-hidden>启用</span>
        </label>
        <div role="radiogroup" aria-label="追加位置" className="flex rounded-lg bg-canvas p-0.5">
          {PLACEMENTS.map((option) => (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={placement === option.value}
              onClick={() => configure({ placement: option.value })}
              className={cn(
                "h-7 rounded-md px-3 transition",
                placement === option.value
                  ? "bg-white/90 font-medium text-accent shadow-sm"
                  : "text-muted hover:text-ink",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
        <div className="ml-auto flex gap-2">
          {images.length > 0 && (
            <Button
              variant="ghost"
              onClick={() => void run(() => api.removeSharedImages(images.map((i) => i.id)))}
            >
              清空
            </Button>
          )}
          {canPickFiles ? (
            <Button onClick={() => void browse()}>
              {images.length > 0 ? "更换文件夹" : "选择文件夹"}
            </Button>
          ) : (
            <form onSubmit={submitPath} className="flex gap-2">
              <TextInput
                value={path}
                onChange={(event) => setPath(event.target.value)}
                placeholder="通用图文件夹路径"
                aria-label="通用图文件夹路径"
                className="w-56"
              />
              <Button type="submit" disabled={path.trim() === ""}>
                载入
              </Button>
            </form>
          )}
        </div>
      </div>
      {placement === "detail" && (
        <p className="mt-3 text-attention">新款直发不支持仅详情图，请改成包含轮播图的选项。</p>
      )}
      {images.length === 0 ? (
        <p className="mt-4 rounded-lg bg-canvas px-5 py-8 text-center text-muted">
          还没有通用图。例如尺寸说明、洗护说明，放进一个文件夹后一起选择。
        </p>
      ) : (
        <SharedImageGrid config={config} run={run} />
      )}
    </>
  );
}

function SharedImageGrid({ config, run }: { config: SharedImageConfig; run: Run }) {
  const { images, enabled } = config;
  const order = useDragOrder(
    images.map((image) => image.id),
    (ids) => void run(() => api.reorderSharedImages(ids)),
  );
  return (
    <ol
      className={cn(
        "mt-5 grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-4 gap-y-5 transition-opacity",
        !enabled && "opacity-45",
      )}
    >
      {images.map((image, index) => (
        <li
          key={image.id}
          {...order.itemProps(index)}
          className={cn(order.isDragging(index) && "opacity-40")}
        >
          <Thumb
            kind="shared"
            id={image.id}
            size="large"
            alt={image.fileName}
            className={cn(
              "aspect-square w-full rounded-lg outline-2 outline-transparent outline-dashed",
              order.isTarget(index) && "outline-ink",
            )}
          />
          <p className="mt-1.5 truncate text-ink" title={image.path}>
            {index + 1}. {image.fileName}
          </p>
          <div className="-ml-2 flex">
            <Button
              variant="ghost"
              square
              aria-label={`前移 ${image.fileName}`}
              disabled={index === 0}
              onClick={() => order.move(index, index - 1)}
            >
              <ArrowLeftIcon size={14} />
            </Button>
            <Button
              variant="ghost"
              square
              aria-label={`后移 ${image.fileName}`}
              disabled={index === images.length - 1}
              onClick={() => order.move(index, index + 1)}
            >
              <ArrowRightIcon size={14} />
            </Button>
            <Button
              variant="ghost"
              square
              aria-label={`移除 ${image.fileName}`}
              className="ml-auto"
              onClick={() => void run(() => api.removeSharedImages([image.id]))}
            >
              <TrashIcon size={14} />
            </Button>
          </div>
        </li>
      ))}
    </ol>
  );
}

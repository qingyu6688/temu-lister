import { FolderPlusIcon, MagnifyingGlassIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";

import { PageHeader } from "@/components/PageLayout";
import { ImportDialog } from "@/components/products/ImportDialog";
import { ProductBrowser } from "@/components/products/ProductBrowser";
import { ProductInspector } from "@/components/products/ProductInspector";
import { ProductToolbar } from "@/components/products/ProductToolbar";
import { SelectionBar } from "@/components/products/SelectionBar";
import { Button } from "@/components/ui/Button";
import { useProductStore } from "@/stores/products";
import { cn } from "@/utils/cn";

const FOLDER_EXAMPLE = `12月新款
├─ 挂布-01
│  ├─ 1.jpg
│  ├─ 2.jpg
│  └─ title.txt
└─ 挂布-02
   └─ 1.jpg`;

export function ProductsPage() {
  const { items, counts, loaded, loading, loadError, detail, query, reload, setFilter } =
    useProductStore();
  const [importing, setImporting] = useState(false);
  const [params] = useSearchParams();
  const productId = Number(params.get("product"));

  useEffect(() => {
    // 通用图设置会影响商品状态，每次回到本页都重新读取
    let active = true;
    void reload().then(() => {
      if (active && Number.isSafeInteger(productId) && productId > 0) {
        void useProductStore.getState().open(productId);
      }
    });
    return () => {
      active = false;
    };
  }, [productId, reload]);

  const openImport = () => setImporting(true);
  const isEmpty = loaded && !loadError && !loading && counts.total === 0;

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="商品" description={`${counts.total} 款商品，${counts.images} 张图片`}>
        {!isEmpty && (
          <>
            <label className="relative ml-auto w-full max-w-[420px]">
              <MagnifyingGlassIcon
                size={16}
                className="pointer-events-none absolute top-2.5 left-3 text-muted"
              />
              <input
                type="search"
                value={query}
                onChange={(event) => setFilter({ query: event.target.value })}
                placeholder="搜索标题、文件夹、货号或状态"
                aria-label="搜索商品"
                className="h-9 w-full rounded-lg border border-line-strong bg-white pr-4 pl-9 text-ink placeholder:text-muted"
              />
            </label>
            <Button variant="primary" className="h-9 px-4" onClick={openImport}>
              <FolderPlusIcon size={18} weight="fill" />
              导入文件夹
            </Button>
          </>
        )}
      </PageHeader>

      {isEmpty ? (
        <FirstRun onImport={openImport} />
      ) : (
        <div
          className={cn(
            "grid min-h-0 flex-1 gap-3",
            detail && "grid-cols-[minmax(0,1fr)_clamp(342px,29vw,420px)]",
          )}
        >
          <section
            aria-label="商品"
            className="relative flex min-h-0 min-w-0 flex-col overflow-hidden panel rounded-xl"
          >
            <ProductToolbar />
            {loadError ? (
              <div role="alert" className="m-auto max-w-md p-4 text-center">
                <p className="mb-3 break-words text-danger">{loadError}</p>
                <Button onClick={() => void reload()}>重新读取</Button>
              </div>
            ) : !loaded || (loading && !items.length) ? (
              <p role="status" className="m-auto text-muted">
                正在读取商品…
              </p>
            ) : items.length === 0 ? (
              <div className="m-auto text-center">
                <p className="mb-3 text-muted">没有符合条件的商品</p>
                <Button onClick={() => setFilter({ query: "", status: "" })}>清除筛选</Button>
              </div>
            ) : (
              <ProductBrowser />
            )}
            <SelectionBar />
          </section>
          {detail && <ProductInspector detail={detail} />}
        </div>
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
    </div>
  );
}

function FirstRun({ onImport }: { onImport: () => void }) {
  return (
    <section className="grid min-h-0 flex-1 place-items-center panel rounded-xl">
      <div className="grid grid-cols-[320px_auto] items-center gap-16">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-ink">导入第一批商品</h2>
          <p className="mt-2 mb-6 text-sm leading-6">
            把每款商品的图片放进单独的文件夹，再选择它们的总目录。标题写在 title.txt
            里会自动读取，没有也可以导入后再补。
          </p>
          <Button variant="primary" onClick={onImport} className="h-11 px-6 text-sm">
            <FolderPlusIcon size={19} weight="fill" />
            导入文件夹
          </Button>
        </div>
        <pre className="rounded-xl bg-sunken px-8 py-7 font-mono text-sm leading-7 text-body">
          {FOLDER_EXAMPLE}
        </pre>
      </div>
    </section>
  );
}

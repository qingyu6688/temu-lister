import { useEffect, useReducer, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { checkTemplate, getTemplate, saveTemplate } from "@/api/publish";
import { getMiaoshouOptions } from "@/api/system";
import { Button } from "@/components/ui/Button";
import { Field, Select, TextInput } from "@/components/ui/Field";
import { hasTemplateTarget, updateTemplateDraft } from "@/stores/settings";
import { showInfo } from "@/stores/toast";
import type { MiaoshouOptions, TemplateCheck, TemplateInput } from "@/types";
import { messageOf } from "@/utils/errors";

const EMPTY: TemplateInput = {
  shopId: "",
  site: "",
  shopTemplate: "",
  productTemplate: "",
  skuTemplate: "",
  freightTemplate: "",
  warehouse: "",
  sizeChart: "",
  madeIn: "",
  stock: "",
};

type TextKey = Exclude<keyof TemplateInput, "shopId" | "site">;

const FIELD_LABELS: Record<TextKey, [string, string]> = {
  shopTemplate: ["店铺模板", "和产品模板至少填一项"],
  productTemplate: ["产品模板", "类目和属性"],
  skuTemplate: ["SKU 模板", "规格、价格、尺寸"],
  sizeChart: ["尺码表", "类目要求时填"],
  freightTemplate: ["运费模板", "模板未指定时填"],
  warehouse: ["发货仓库", "模板未指定时填"],
  madeIn: ["制造地点", "例如中国大陆"],
  stock: ["每个规格的库存", "留空沿用 SKU 模板"],
};

const GROUPS: { title: string; keys: TextKey[] }[] = [
  { title: "模板组合", keys: ["shopTemplate", "productTemplate", "skuTemplate", "sizeChart"] },
  { title: "发货与库存", keys: ["freightTemplate", "warehouse", "madeIn", "stock"] },
];

export function TemplateForm() {
  const [options, setOptions] = useState<MiaoshouOptions | null>(null);
  const [{ input, saved, needsTarget, result }, dispatch] = useReducer(updateTemplateDraft, {
    input: EMPTY,
    saved: false,
    needsTarget: false,
    result: null,
  });
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<"save" | "check" | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([getMiaoshouOptions(), getTemplate()]).then(
      ([loaded, template]) => {
        if (!active) return;
        setOptions(loaded);
        if (template) dispatch({ type: "load", input: { ...EMPTY, ...template }, options: loaded });
      },
      (reason: unknown) => {
        if (active) setError(messageOf(reason));
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  const change = (next: Partial<TemplateInput>): void => {
    dispatch({ type: "change", fields: next });
    setError("");
  };

  const check = async (): Promise<void> => {
    if (busy || !saved) return;
    setBusy("check");
    setError("");
    dispatch({ type: "check", submitted: input, result: null });
    try {
      dispatch({ type: "check", submitted: input, result: await checkTemplate() });
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  const submit = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    if (busy || saved || !options || !hasTemplateTarget(options, input)) return;
    setBusy("save");
    setError("");
    try {
      const stored = { ...EMPTY, ...(await saveTemplate(input)) };
      dispatch({ type: "save", submitted: input, stored });
      showInfo("发布模板已保存");
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  if (!options) {
    if (!error) return <p className="mt-3 text-muted">正在读取发布模板…</p>;
    return (
      <div className="mt-3 flex items-center gap-3">
        <p role="alert" className="text-danger">
          {error}
        </p>
        <Button
          onClick={() => {
            setError("");
            setAttempt((value) => value + 1);
          }}
        >
          重新读取
        </Button>
      </div>
    );
  }
  if (!options.shops.length || !options.sites.length) {
    return (
      <div className="mt-4 rounded-lg bg-canvas p-4">
        <p>
          先到
          <Link to="/connection" className="mx-1 font-medium text-accent underline">
            连接设置
          </Link>
          测试连接，读取店铺和站点。
        </p>
        {needsTarget && (
          <p className="mt-1 text-attention">
            已保留原模板内容。请在连接后重新选择店铺和站点，再保存模板。
          </p>
        )}
      </div>
    );
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="mt-5">
      <fieldset disabled={!!busy} className="space-y-5">
        <section>
          <h3 className="mb-2 font-semibold text-ink">发布目标</h3>
          {needsTarget && (
            <p role="status" className="mb-2 text-attention">
              原模板的发布目标需要重新核对。请选择店铺和站点，确认其余字段后保存。
            </p>
          )}
          <div className="grid grid-cols-2 gap-5">
            <Field label="目标店铺">
              {(id) => (
                <Select
                  id={id}
                  required
                  value={input.shopId}
                  onChange={(event) => change({ shopId: event.target.value })}
                >
                  <option value="">请选择店铺</option>
                  {options.shops.map((shop) => (
                    <option key={shop.shopId} value={shop.shopId}>
                      {shop.name} · {shop.shopId}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="发布站点">
              {(id) => (
                <Select
                  id={id}
                  required
                  value={input.site}
                  onChange={(event) => change({ site: event.target.value })}
                >
                  <option value="">请选择站点</option>
                  {options.sites.map((site) => (
                    <option key={site.site} value={site.site}>
                      {site.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
        </section>
        {GROUPS.map((group) => (
          <section key={group.title}>
            <h3 className="mb-2 font-semibold text-ink">{group.title}</h3>
            <div className="grid grid-cols-2 gap-x-5 gap-y-3 min-[1260px]:grid-cols-4">
              {group.keys.map((key) => (
                <Field key={key} label={FIELD_LABELS[key][0]} hint={FIELD_LABELS[key][1]}>
                  {(id) => (
                    <TextInput
                      id={id}
                      value={input[key]}
                      inputMode={key === "stock" ? "numeric" : undefined}
                      onChange={(event) => change({ [key]: event.target.value })}
                    />
                  )}
                </Field>
              ))}
            </div>
          </section>
        ))}
      </fieldset>
      <div className="mt-5 flex flex-wrap items-center gap-2">
        <Button
          type="submit"
          variant={saved ? "secondary" : "primary"}
          disabled={!!busy || saved || !hasTemplateTarget(options, input)}
        >
          {busy === "save" ? "正在保存" : saved ? "模板已保存" : "保存模板"}
        </Button>
        <Button
          variant={saved ? "primary" : "secondary"}
          disabled={!!busy || !saved}
          onClick={() => void check()}
        >
          {busy === "check" ? "正在检查，约 20 秒" : "检查模板"}
        </Button>
        <span className="text-xs text-muted">
          {saved ? "检查会在妙手空白表单套用模板，不保存、不发布。" : "保存后可检查模板。"}
        </span>
      </div>
      {result && <CheckResult result={result} />}
      {error && (
        <p role="alert" className="mt-3 text-danger">
          {error}
        </p>
      )}
    </form>
  );
}

function CheckResult({ result }: { result: TemplateCheck }) {
  if (result.missing.length === 0) {
    return (
      <p className="mt-3 rounded-lg bg-success-soft px-4 py-3 text-success">
        模板完整，共 {result.skuCount} 个 SKU。商品的标题和图片会在发布时填入。
      </p>
    );
  }
  return (
    <div className="mt-3 rounded-lg bg-attention-soft px-4 py-3 text-attention">
      <p className="font-semibold">套用模板后，这些必填项还是空的</p>
      <p className="mt-0.5">{result.missing.join("、")}</p>
      <p className="mt-1.5">上面有对应输入框的直接填，其余请在妙手里补进模板，再回来检查。</p>
    </div>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { checkTemplate, getTemplate, saveTemplate } from "@/api/publish";
import { getMiaoshouOptions } from "@/api/system";
import { Button } from "@/components/ui/Button";
import { Field, Select, TextInput } from "@/components/ui/Field";
import { showError, showInfo } from "@/stores/toast";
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

/** 名称都要和妙手里显示的完全一致；留空的项沿用模板里的值。 */
const TEXT_FIELDS: {
  key: Exclude<keyof TemplateInput, "shopId" | "site">;
  label: string;
  hint: string;
}[] = [
  { key: "shopTemplate", label: "店铺模板", hint: "和产品模板至少填一个" },
  { key: "productTemplate", label: "产品模板", hint: "类目和属性" },
  { key: "skuTemplate", label: "SKU 模板", hint: "规格、价格、尺寸" },
  { key: "freightTemplate", label: "运费模板", hint: "模板里没有时填" },
  { key: "warehouse", label: "发货仓库", hint: "模板里没有时填" },
  { key: "sizeChart", label: "尺码表", hint: "类目要求时填" },
  { key: "madeIn", label: "制造地点", hint: "例如 中国大陆" },
  { key: "stock", label: "每个规格的库存", hint: "留空用 SKU 模板的" },
];

export function TemplateForm() {
  const [options, setOptions] = useState<MiaoshouOptions | null>(null);
  const [input, setInput] = useState<TemplateInput>(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"save" | "check" | null>(null);
  const [saved, setSaved] = useState(false);
  const [result, setResult] = useState<TemplateCheck | null>(null);

  useEffect(() => {
    Promise.all([getMiaoshouOptions(), getTemplate()]).then(([loaded, template]) => {
      setOptions(loaded);
      if (template) {
        // 旧版本保存的模板没有运费模板
        setInput({ ...EMPTY, ...template });
        setSaved(true);
      }
    }, showError);
  }, []);

  const change = (next: Partial<TemplateInput>) => {
    setInput((value) => ({ ...value, ...next }));
    // 改过之后要先保存再检查，旧结果也不再适用
    setSaved(false);
    setResult(null);
  };

  const check = async () => {
    setBusy("check");
    setError("");
    setResult(null);
    try {
      setResult(await checkTemplate());
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy("save");
    setError("");
    try {
      await saveTemplate(input);
      setSaved(true);
      showInfo("发布模板已保存");
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  if (!options) return null;
  if (options.shops.length === 0) {
    return (
      <p className="mt-3">
        还没有店铺信息。先到
        <Link to="/connection" className="mx-1 rounded font-medium text-accent underline">
          连接设置
        </Link>
        测试连接，读取到店铺后再回来选择。
      </p>
    );
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="mt-4">
      <div className="grid grid-cols-2 gap-x-5 gap-y-4 lg:grid-cols-3">
        <Field label="目标店铺">
          {(id) => (
            <Select
              id={id}
              value={input.shopId}
              onChange={(event) => change({ shopId: event.target.value })}
            >
              <option value="">请选择</option>
              {options.shops.map((shop) => (
                <option key={shop.shopId} value={shop.shopId}>
                  {shop.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="发布站点">
          {(id) => (
            <Select
              id={id}
              value={input.site}
              onChange={(event) => change({ site: event.target.value })}
            >
              <option value="">请选择</option>
              {options.sites.map((site) => (
                <option key={site.site} value={site.site}>
                  {site.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {TEXT_FIELDS.map(({ key, label, hint }) => (
          <Field key={key} label={label} hint={hint}>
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
      <div className="mt-4 flex items-center gap-2">
        <Button type="submit" variant="primary" disabled={busy !== null}>
          {busy === "save" ? "正在保存" : "保存模板"}
        </Button>
        <Button disabled={busy !== null || !saved} onClick={() => void check()}>
          {busy === "check" ? "正在妙手页面检查，约 20 秒" : "检查模板"}
        </Button>
        <span className="text-muted">检查会在妙手空白表单里套用模板，不保存、不发布。</span>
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
      <p className="mt-3 rounded-2xl bg-success-soft px-4 py-3 text-success">
        模板完整，共 {result.skuCount} 个 SKU。商品的标题和图片会在发布时填入。
      </p>
    );
  }
  return (
    <div className="mt-3 rounded-2xl bg-attention-soft px-4 py-3 text-attention">
      <p className="font-semibold">套用模板后，这些必填项还是空的</p>
      <p className="mt-0.5">{result.missing.join("、")}</p>
      <p className="mt-1.5">上面有对应输入框的直接填，其余请在妙手里补进模板，再回来检查。</p>
    </div>
  );
}

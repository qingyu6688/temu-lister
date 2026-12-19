import { Tabs } from "radix-ui";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";

import { openMiaoshouWindow } from "@/api/publish";
import { getConnection, getMiaoshouOptions, saveConnection, testConnection } from "@/api/system";
import { PageLayout } from "@/components/PageLayout";
import { TitleSettings } from "@/components/settings/TitleSettings";
import { Button } from "@/components/ui/Button";
import { Field, TextInput } from "@/components/ui/Field";
import { connectionActions } from "@/stores/settings";
import { showError, showInfo } from "@/stores/toast";
import type { ConnectionSettings, Shop } from "@/types";
import { messageOf } from "@/utils/errors";

interface ShopResult {
  source: "cache" | "test";
  shops: Shop[];
}

export function ConnectionPage() {
  const [params, setParams] = useSearchParams();
  const titles = params.get("tab") === "titles";
  return (
    <Tabs.Root
      className="h-full"
      value={titles ? "titles" : "erp"}
      onValueChange={(value) =>
        setParams(value === "titles" ? { tab: value } : {}, { replace: true })
      }
    >
      <PageLayout
        title="连接设置"
        description={
          titles
            ? "标题服务单独配置，与妙手凭据无关。保存设置不会生成标题。"
            : "开放平台用于读取店铺和回查任务，新款直发还需登录妙手网页。"
        }
        actions={
          <Tabs.List
            aria-label="连接服务"
            className="flex rounded-lg border border-line bg-sunken p-0.5"
          >
            {[
              ["erp", "妙手 ERP"],
              ["titles", "AI 英文标题"],
            ].map(([value, label]) => (
              <Tabs.Trigger
                key={value}
                value={value}
                className="h-7 rounded-md px-3.5 text-muted transition hover:text-ink data-[state=active]:bg-white data-[state=active]:font-medium data-[state=active]:text-accent data-[state=active]:shadow-sm"
              >
                {label}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
        }
      >
        {/* 切换标签时保留两张表单的未保存输入，离开连接页时再释放。 */}
        <Tabs.Content value="erp" forceMount className="data-[state=inactive]:hidden">
          <MiaoshouSettings />
        </Tabs.Content>
        <Tabs.Content value="titles" forceMount className="data-[state=inactive]:hidden">
          <TitleSettings />
        </Tabs.Content>
      </PageLayout>
    </Tabs.Root>
  );
}

function MiaoshouSettings() {
  const [appKey, setAppKey] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [saved, setSaved] = useState<ConnectionSettings | null>(null);
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ShopResult | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { changed, needsSecret, canSave, canTest } = connectionActions(saved, appKey, appSecret);

  useEffect(() => {
    let active = true;
    Promise.all([getConnection(), getMiaoshouOptions()]).then(
      ([settings, options]) => {
        if (!active) return;
        setAppKey(settings.appKey);
        setSaved(settings);
        if (options.shops.length > 0) setResult({ source: "cache", shops: options.shops });
      },
      (reason: unknown) => {
        if (active) setError(messageOf(reason));
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  const save = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    if (!canSave || busy) return;
    setBusy("save");
    setError("");
    try {
      const settings = await saveConnection(appKey.trim(), appSecret.trim());
      setSaved(settings);
      setAppKey(settings.appKey);
      setAppSecret("");
      setResult(null);
      showInfo("连接设置已保存，请重新测试连接并核对发布目标。");
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  const openWindow = async (): Promise<void> => {
    setOpening(true);
    try {
      await openMiaoshouWindow();
    } catch (reason) {
      showError(reason);
    } finally {
      setOpening(false);
    }
  };

  const test = async (): Promise<void> => {
    if (!canTest || busy) return;
    setBusy("test");
    setError("");
    setResult(null);
    try {
      setResult({ source: "test", shops: (await testConnection()).shops });
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid grid-cols-[minmax(280px,32%)_minmax(0,1fr)] items-start gap-8">
      <div className="space-y-6">
        <form onSubmit={(event) => void save(event)} className="space-y-4">
          <h2 className="text-[15px] font-semibold text-ink">妙手开放平台</h2>
          <fieldset disabled={!saved || !!busy} className="space-y-4">
            <Field label="AppKey">
              {(id) => (
                <TextInput
                  id={id}
                  value={appKey}
                  autoComplete="off"
                  onChange={(event) => {
                    setAppKey(event.target.value);
                    setError("");
                  }}
                />
              )}
            </Field>
            <Field label="AppSecret" hint="加密保存在本机">
              {(id) => (
                <TextInput
                  id={id}
                  type="password"
                  value={appSecret}
                  autoComplete="new-password"
                  placeholder={needsSecret ? "填写对应的 AppSecret" : "已保存，留空不修改"}
                  onChange={(event) => {
                    setAppSecret(event.target.value);
                    setError("");
                  }}
                />
              )}
            </Field>
          </fieldset>
          {saved && changed && (
            <p className="text-xs text-attention">
              {needsSecret && saved.hasSecret
                ? "更换 AppKey 时，请同时填写新的 AppSecret。"
                : "修改后请先保存，再测试连接。"}
              {saved.hasSecret && "更换凭据后需重新选择店铺和站点。"}
            </p>
          )}
          {error && (
            <p role="alert" className="break-words text-danger">
              {error}
            </p>
          )}
          {!saved && error ? (
            <Button
              onClick={() => {
                setError("");
                setAttempt((value) => value + 1);
              }}
            >
              重新读取
            </Button>
          ) : (
            <div className="flex gap-2">
              <Button
                type="submit"
                variant={canTest ? "secondary" : "primary"}
                disabled={!!busy || !canSave}
              >
                {busy === "save" ? "正在保存" : "保存设置"}
              </Button>
              <Button
                variant={canTest ? "primary" : "secondary"}
                disabled={!!busy || !canTest}
                onClick={() => void test()}
              >
                {busy === "test" ? "正在读取" : "测试连接"}
              </Button>
            </div>
          )}
        </form>
        <section className="border-t border-line pt-5">
          <h2 className="text-[15px] font-semibold text-ink">妙手网页</h2>
          <p className="mt-1 mb-3 text-muted">
            请在专用窗口登录妙手并核对店铺授权。登录状态保存在本机。
          </p>
          <Button disabled={opening} onClick={() => void openWindow()}>
            {opening ? "正在打开" : "登录或打开妙手窗口"}
          </Button>
        </section>
      </div>
      <section aria-label="半托店铺" className="min-w-0 border-l border-line pl-6">
        <h2 className="text-[15px] font-semibold text-ink">Temu 半托店铺</h2>
        <ShopResults
          result={changed ? null : result}
          placeholder={
            !saved
              ? error
                ? "连接设置读取失败。"
                : "正在读取连接设置…"
              : busy === "test"
                ? "正在读取店铺和站点…"
                : changed
                  ? "请先保存当前凭据，再测试连接。"
                  : "点击「测试连接」读取半托店铺。此操作不会创建或发布商品。"
          }
        />
      </section>
    </div>
  );
}

function ShopResults({ result, placeholder }: { result: ShopResult | null; placeholder: string }) {
  if (!result) return <p className="mt-2 text-muted">{placeholder}</p>;
  if (!result.shops.length) {
    return (
      <p className="mt-2 text-attention">本次连接未读取到半托店铺，请在妙手中核对店铺授权。</p>
    );
  }
  return (
    <>
      <p className="mt-1 mb-4 text-muted">
        {result.source === "cache"
          ? `上次缓存 ${result.shops.length} 家，当前连接未验证。`
          : `本次测试读取 ${result.shops.length} 家，网页登录和店铺授权需单独核对。`}
      </p>
      <table className="w-full table-fixed text-left">
        <thead className="border-b border-line-strong text-xs text-muted">
          <tr>
            <th className="w-[34%] py-2 font-normal">店铺 / ID</th>
            <th className="w-[18%] font-normal">站点</th>
            <th className="w-[20%] font-normal">接口状态</th>
            <th className="font-normal">授权到期</th>
          </tr>
        </thead>
        <tbody data-selectable>
          {result.shops.map((shop) => (
            <tr
              key={shop.shopId}
              className="border-b border-line align-top [&_td]:py-3 [&_td]:pr-2 [&_td]:break-words"
            >
              <td>
                <div className="font-medium text-ink">{shop.name}</div>
                <div className="text-xs text-muted">{shop.shopId}</div>
              </td>
              <td>{shop.siteName || "未返回"}</td>
              <td>{shop.status || "未验证"}</td>
              <td>{shop.expiresAt || "未返回"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

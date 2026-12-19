import { useEffect, useState, type FormEvent } from "react";

import { openMiaoshouWindow } from "@/api/publish";
import { getConnection, getMiaoshouOptions, saveConnection, testConnection } from "@/api/system";
import { PageLayout } from "@/components/PageLayout";
import { Button } from "@/components/ui/Button";
import { Field, TextInput } from "@/components/ui/Field";
import { showError, showInfo } from "@/stores/toast";
import type { Shop } from "@/types";
import { messageOf } from "@/utils/errors";

export function ConnectionPage() {
  const [appKey, setAppKey] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [hasSecret, setHasSecret] = useState(false);
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const [shops, setShops] = useState<Shop[] | null>(null);

  useEffect(() => {
    getConnection().then((settings) => {
      setAppKey(settings.appKey);
      setHasSecret(settings.hasSecret);
    }, showError);
  }, []);

  useEffect(() => {
    getMiaoshouOptions().then((options) => {
      if (options.shops.length > 0) setShops(options.shops);
    }, showError);
  }, []);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy("save");
    setError("");
    try {
      const settings = await saveConnection(appKey, appSecret);
      setHasSecret(settings.hasSecret);
      setAppSecret("");
      setShops(null);
      showInfo("连接设置已保存");
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  const openWindow = async () => {
    setOpening(true);
    try {
      await openMiaoshouWindow();
    } catch (reason) {
      showError(reason);
    } finally {
      setOpening(false);
    }
  };

  const test = async () => {
    setBusy("test");
    setError("");
    setShops(null);
    try {
      setShops((await testConnection()).shops);
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  return (
    <PageLayout
      title="连接设置"
      description="在妙手「开放平台」创建应用后，把 AppKey 和 AppSecret 填到这里。"
    >
      <div className="grid grid-cols-[minmax(300px,380px)_minmax(0,1fr)] items-start gap-8">
        <div className="space-y-8">
          <form onSubmit={(event) => void save(event)} className="space-y-4">
            <h2 className="text-[15px] font-semibold text-ink">妙手开放平台</h2>
            <Field label="AppKey">
              {(id) => (
                <TextInput
                  id={id}
                  value={appKey}
                  autoComplete="off"
                  onChange={(event) => setAppKey(event.target.value)}
                />
              )}
            </Field>
            <Field label="AppSecret" hint="加密保存在本机，不会再显示">
              {(id) => (
                <TextInput
                  id={id}
                  type="password"
                  value={appSecret}
                  autoComplete="new-password"
                  placeholder={hasSecret ? "已保存，留空表示不修改" : ""}
                  onChange={(event) => setAppSecret(event.target.value)}
                />
              )}
            </Field>
            {error && (
              <p role="alert" className="text-danger">
                {error}
              </p>
            )}
            <div className="flex gap-2">
              <Button type="submit" variant="primary" disabled={busy !== null}>
                {busy === "save" ? "正在保存" : "保存"}
              </Button>
              <Button disabled={busy !== null || !hasSecret} onClick={() => void test()}>
                {busy === "test" ? "正在连接妙手" : "测试连接"}
              </Button>
            </div>
          </form>
          <section>
            <h2 className="text-[15px] font-semibold text-ink">妙手网页</h2>
            <p className="mt-1 mb-3 text-muted">
              新款直发要用专用浏览器窗口操作妙手网页。首次使用请打开后自己登录，登录状态会保存在本机。
            </p>
            <Button disabled={opening} onClick={() => void openWindow()}>
              {opening ? "正在打开" : "登录或打开妙手窗口"}
            </Button>
          </section>
        </div>

        <section aria-label="半托店铺" className="rounded-xl bg-canvas p-5">
          <h2 className="mb-3 text-[15px] font-semibold text-ink">
            {shops ? `已读取 ${shops.length} 家半托店铺` : "半托店铺"}
          </h2>
          {shops && shops.length > 0 ? (
            <ShopTable shops={shops} />
          ) : (
            <p className="max-w-[36em] text-muted">
              {shops
                ? "这个妙手账号下没有 Temu 半托店铺，请先在妙手里授权店铺。"
                : "保存后点「测试连接」，这里会列出能读取到的店铺。测试只读取店铺，不会创建或发布商品。"}
            </p>
          )}
        </section>
      </div>
    </PageLayout>
  );
}

function ShopTable({ shops }: { shops: Shop[] }) {
  return (
    <table className="w-full text-left">
      <thead className="border-b border-line-strong text-xs text-muted">
        <tr>
          <th className="py-2 font-normal">店铺</th>
          <th className="font-normal">店铺 ID</th>
          <th className="font-normal">站点</th>
          <th className="font-normal">授权到期</th>
        </tr>
      </thead>
      <tbody data-selectable>
        {shops.map((shop) => (
          <tr key={shop.shopId} className="border-b border-line">
            <td className="py-2.5 font-medium text-ink">{shop.name}</td>
            <td>{shop.shopId}</td>
            <td>{shop.siteName || "未返回"}</td>
            <td>{shop.expiresAt || "未返回"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

import { describe, expect, it } from "vitest";

import type { TitleSettings, TitleSettingsDraft } from "@/types/titleSettings";

import { titleDraft, titleSettingsActions } from "./titleSettings";

const saved: TitleSettings = {
  baseUrl: "https://example.org/v1",
  hasKey: true,
  ready: true,
  protocol: "responses",
  model: "vision",
  prompt: "只写英文标题",
  defaultPrompt: "默认提示词",
  batchLimit: 10,
  maxLength: 250,
};

function actions(changes: Partial<TitleSettingsDraft>, current: TitleSettings = saved) {
  return titleSettingsActions(current, { ...titleDraft(current), ...changes });
}

describe("AI 英文标题设置", () => {
  it("已存配置只读模型，空密钥不回传，保存时剔除服务端字段", () => {
    const state = actions({});
    expect(state).toMatchObject({ canSave: false, canRead: true, changed: false });
    expect(state.input).toStrictEqual({
      baseUrl: saved.baseUrl,
      protocol: "responses",
      model: "vision",
      batchLimit: 10,
      maxLength: 250,
      prompt: saved.prompt,
    });
  });

  it("模型可稍后填写，保存远程密钥后无需先选模型也可读取列表", () => {
    expect(actions({}, { ...saved, ready: false, hasKey: false, model: "" }).canRead).toBe(false);
    expect(actions({}, { ...saved, ready: false, model: "" }).canRead).toBe(true);
    expect(actions({ model: "" })).toMatchObject({ canSave: true, canRead: false });
  });

  it.each(["http://localhost:4000/v1", "http://127.0.0.1:9999", "https://[::1]/api"])(
    "本机地址 %s 支持免密钥读取模型",
    (baseUrl) => {
      const local = { ...saved, baseUrl, hasKey: false };
      expect(actions({}, local)).toMatchObject({ local: true, canRead: true });
    },
  );

  it.each([
    "http://example.org/v1",
    "https://name@example.org",
    "https://@example.org",
    "http://127.1/v1",
    "http://localhost:0/v1",
    "https:///example.org",
    "https://sample.org?query",
    "https://sample.org#frag",
    "https://",
    "file:///demo",
  ])("拒绝无效地址 %s", (baseUrl) => {
    const result = actions({ baseUrl, clearKey: true });
    expect(result.canSave).toBe(false);
    expect(result.issue).toBeTruthy();
    expect(result.issue).not.toContain(baseUrl);
  });

  it("地址变更时必须换密钥或明确清除，连本机时也不自动携带旧密钥", () => {
    const baseUrl = "http://localhost:11555/v1";
    expect(actions({ baseUrl })).toMatchObject({
      changedAddress: true,
      canRead: false,
      canSave: false,
    });
    expect(actions({ baseUrl, clearKey: true })).toMatchObject({
      canRead: false,
      canSave: true,
      input: { clearKey: true },
    });
    expect(actions({ baseUrl, apiKey: " demo " })).toMatchObject({
      canRead: false,
      canSave: true,
      input: { apiKey: "demo" },
    });
    expect(actions({ baseUrl: saved.baseUrl + "/" }).changedAddress).toBe(false);
  });

  it.each([
    { apiKey: "de mo" },
    { apiKey: " " },
    { apiKey: "a".repeat(4097) },
    { apiKey: "demo", clearKey: true },
  ])("拒绝无效或冲突的密钥操作 %#", (changes) => {
    expect(actions(changes)).toMatchObject({ canRead: false, canSave: false });
  });

  it.each([
    { protocol: "chat" as const },
    { prompt: saved.defaultPrompt },
    { model: "other" },
    { batchLimit: "50" },
    { maxLength: "1" },
    { clearKey: true },
    { apiKey: "demo" },
  ])("有待保存的更改时禁用读取列表 %#", (changes) => {
    expect(actions(changes)).toMatchObject({ changed: true, canRead: false, canSave: true });
  });

  it.each([
    { maxLength: "251" },
    { maxLength: "" },
    { maxLength: "2.5" },
    { batchLimit: "0" },
    { batchLimit: "51" },
    { batchLimit: "2e1" },
    { prompt: "  " },
    { prompt: "图".repeat(4001) },
    { model: "x".repeat(257) },
  ])("数字需在范围内且为整数，提示词必填，模型名称不可超长 %#", (changes) => {
    expect(actions(changes)).toMatchObject({ canRead: false, canSave: false });
  });

  it("长度与后端一致，包含非基本平面字符的提示词按 Unicode 码点计数", () => {
    expect(actions({ prompt: "🌿".repeat(4000) }).canSave).toBe(true);
  });
});

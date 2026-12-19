import { expect, it, vi } from "vitest";

import { call } from "./client";
import { getTitleSettings, listTitleModels, saveTitleSettings } from "./titleSettings";

vi.mock("./client");

it("标题配置与妙手凭据分离，读取模型不携带草稿或图片", async () => {
  const params = {
    baseUrl: "https://example.org/v1",
    protocol: "chat" as const,
    model: "",
    maxLength: 120,
    batchLimit: 5,
    prompt: "只返回英文标题",
    clearKey: true,
  };
  await getTitleSettings();
  await saveTitleSettings(params);
  await listTitleModels();
  expect(vi.mocked(call).mock.calls).toStrictEqual([
    ["titles.settings"],
    ["titles.save", params],
    ["titles.models"],
  ]);
});

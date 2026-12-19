import { describe, expect, it } from "vitest";

import type { MiaoshouOptions, TemplateInput } from "@/types";

import { connectionActions, hasTemplateTarget, updateTemplateDraft } from "./settings";

describe("连接设置", () => {
  const saved = { appKey: "旧应用", hasSecret: true };
  it("更换应用时必须填写对应密钥，保存前不能测试旧凭据", () => {
    expect(connectionActions(saved, "新应用", "")).toMatchObject({
      canSave: false,
      canTest: false,
      needsSecret: true,
    });
    expect(connectionActions(saved, "新应用", "临时模拟值")).toMatchObject({
      canSave: true,
      canTest: false,
    });
    expect(connectionActions(saved, "旧应用", "临时模拟值")).toMatchObject({
      canSave: true,
      canTest: false,
    });
    expect(connectionActions(saved, "旧应用", "")).toMatchObject({ canSave: false, canTest: true });
  });
  it("配置尚未读取或没有保存密钥时禁止测试", () => {
    expect(connectionActions(null, "", "").canTest).toBe(false);
    expect(connectionActions({ ...saved, hasSecret: false }, "旧应用", "").canTest).toBe(false);
  });
});

describe("模板发布目标", () => {
  const options: MiaoshouOptions = {
    shops: [{ shopId: "1", name: "店铺甲", siteName: "美国", status: "", expiresAt: "" }],
    sites: [{ site: "US", name: "美国" }],
  };
  const template: TemplateInput = {
    shopId: "1",
    site: "US",
    shopTemplate: "毛毯",
    productTemplate: "",
    skuTemplate: "",
    freightTemplate: "",
    warehouse: "",
    sizeChart: "",
    madeIn: "",
    stock: "",
  };
  it("旧模板待重新核验或发布目标已失效时不能按已保存模板检查", () => {
    expect(hasTemplateTarget(options, template)).toBe(true);
    expect(hasTemplateTarget(options, { ...template, shopId: "", site: "" })).toBe(false);
    expect(hasTemplateTarget(options, { ...template, shopId: "2" })).toBe(false);
    expect(hasTemplateTarget(options, { ...template, site: "DE" })).toBe(false);
  });

  const initial = { input: template, saved: true, needsTarget: false, result: null };

  it("目标失效后清空店铺站点，保留其余模板字段供核对", () => {
    const next = updateTemplateDraft(initial, {
      type: "load",
      input: template,
      options: { ...options, shops: [] },
    });
    expect(next).toMatchObject({
      input: { shopId: "", site: "", shopTemplate: "毛毯" },
      saved: false,
      needsTarget: true,
    });
  });

  it("检查旧模板、保存旧模板的延迟响应均不能覆盖新编辑", () => {
    const report = { missing: [], skuCount: 5 };
    const changed = updateTemplateDraft(initial, {
      type: "change",
      fields: { productTemplate: "新款" },
    });
    expect(
      updateTemplateDraft(changed, { type: "check", submitted: template, result: report }),
    ).toBe(changed);
    expect(
      updateTemplateDraft(changed, { type: "save", submitted: template, stored: template }),
    ).toBe(changed);
    expect(changed.saved).toBe(false);
    const saved = updateTemplateDraft(changed, {
      type: "save",
      submitted: changed.input,
      stored: { ...changed.input },
    });
    expect(saved.saved).toBe(true);
    expect(
      updateTemplateDraft(saved, { type: "check", submitted: template, result: report }).result,
    ).toBeNull();
    expect(
      updateTemplateDraft(saved, { type: "check", submitted: saved.input, result: report }).result,
    ).toEqual(report);
  });
});

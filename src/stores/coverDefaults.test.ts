import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/products";
import type { CoverDefaults } from "@/types";

import { useCoverDefaultsStore } from "./coverDefaults";

vi.mock("@/api/products");

const enabled: CoverDefaults = { enabled: true, position: 3 };
const disabled: CoverDefaults = { ...enabled, enabled: false };
const state = useCoverDefaultsStore.getState;

beforeEach(() => {
  vi.resetAllMocks();
  useCoverDefaultsStore.setState(useCoverDefaultsStore.getInitialState());
});

describe("默认主图设置", () => {
  it("首次并发读取只请求一次，切换商品再次读取时复用已加载的设置", async () => {
    expect(state()).toMatchObject({ rule: null, busy: false, error: "" });
    vi.mocked(api.getCoverDefaults).mockResolvedValue(enabled);
    const first = state().load();
    const second = state().load();
    expect(state().busy).toBe(true);
    await Promise.all([first, second]);
    expect(state()).toMatchObject({ rule: enabled, busy: false, error: "" });
    await state().load();
    expect(api.getCoverDefaults).toHaveBeenCalledTimes(1);
  });

  it("首次读取失败保留空状态，重试成功后清除错误", async () => {
    vi.mocked(api.getCoverDefaults)
      .mockRejectedValueOnce(new Error("本地数据库暂不可用"))
      .mockResolvedValueOnce(disabled);
    await state().load();
    expect(state()).toMatchObject({ rule: null, busy: false });
    expect(state().error).toContain("本地数据库暂不可用");
    await state().load();
    expect(api.getCoverDefaults).toHaveBeenCalledTimes(2);
    expect(state()).toMatchObject({ rule: disabled, busy: false, error: "" });
  });

  it("设置尚未读取或正在读取时不能用临时选项覆盖已有设置", async () => {
    vi.mocked(api.getCoverDefaults).mockResolvedValue(enabled);
    await state().save(disabled);
    const first = state().load();
    await Promise.all([first, state().save(disabled)]);
    expect(api.saveCoverDefaults).not.toHaveBeenCalled();
    expect(state()).toMatchObject({ rule: enabled, busy: false, error: "" });
  });

  it("关闭默认主图时记住已选序号，后续读取不会覆盖保存结果", async () => {
    useCoverDefaultsStore.setState({ rule: enabled });
    vi.mocked(api.saveCoverDefaults).mockResolvedValue(disabled);
    await state().save(disabled);
    expect(api.saveCoverDefaults).toHaveBeenCalledWith({ enabled: false, position: 3 });
    await state().load();
    expect(api.getCoverDefaults).not.toHaveBeenCalled();
    expect(state()).toMatchObject({ rule: disabled, busy: false, error: "" });
  });

  it("保存失败保留上次生效的设置，重试成功再更新", async () => {
    useCoverDefaultsStore.setState({ rule: enabled });
    const next = { enabled: true, position: 5 };
    vi.mocked(api.saveCoverDefaults)
      .mockRejectedValueOnce(new Error("本地数据库只读"))
      .mockResolvedValueOnce(next);
    await state().save(next);
    expect(state()).toMatchObject({ rule: enabled, busy: false });
    expect(state().error).toContain("本地数据库只读");
    await state().save(next);
    expect(state()).toMatchObject({ rule: next, busy: false, error: "" });
  });

  it("保存中再次操作不会重复提交或覆盖第一次选择", async () => {
    useCoverDefaultsStore.setState({ rule: disabled });
    vi.mocked(api.saveCoverDefaults).mockResolvedValue(enabled);
    const first = state().save(enabled);
    const second = state().save({ enabled: true, position: 4 });
    expect(state().busy).toBe(true);
    await Promise.all([first, second]);
    expect(api.saveCoverDefaults).toHaveBeenCalledTimes(1);
    expect(api.saveCoverDefaults).toHaveBeenCalledWith(enabled);
    expect(state()).toMatchObject({ rule: enabled, busy: false, error: "" });
  });
});

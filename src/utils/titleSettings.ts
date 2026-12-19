import type { TitleSettings, TitleSettingsDraft, TitleSettingsInput } from "@/types/titleSettings";
import { TITLE_MAX_LENGTH } from "@/utils/constants";

export const MAX_PROMPT = 4000;
export const MAX_BATCH = 50;
const LOCAL_ADDRESS = /^https?:\/\/(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:\/|$)/i;

interface SettingsActions {
  input: TitleSettingsInput;
  changed: boolean;
  changedAddress: boolean;
  local: boolean;
  issue: string;
  canSave: boolean;
  canRead: boolean;
}

export function titleDraft(saved: TitleSettings): TitleSettingsDraft {
  return {
    baseUrl: saved.baseUrl,
    protocol: saved.protocol,
    model: saved.model,
    prompt: saved.prompt,
    maxLength: String(saved.maxLength),
    batchLimit: String(saved.batchLimit),
    apiKey: "",
    clearKey: false,
  };
}

function base(value: string): string {
  return value.trim().replace(/\/+$/, "");
}

function addressInfo(value: string): { valid: boolean; local: boolean } {
  const invalid = { valid: false, local: false };
  if (!/^https?:\/\/[^/]/i.test(value) || value.length > 2048 || /[\s\\?#@]/.test(value)) {
    return invalid;
  }
  try {
    const url = new URL(value);
    if (url.port === "0" || !url.hostname || /^\.+$/.test(url.hostname)) return invalid;
    // 浏览器会自动把 127.1 等写法扩展为 127.0.0.1，免密钥范围与后端按原文对齐。
    const local = LOCAL_ADDRESS.test(value);
    return { valid: local || url.protocol === "https:", local };
  } catch {
    return invalid;
  }
}

function positive(value: string, limit: number): boolean {
  return /^\d+$/.test(value) && Number(value) > 0 && Number(value) <= limit;
}

function validate(draft: TitleSettingsDraft, addressValid: boolean, needsKey: boolean): string {
  if (!addressValid)
    return "请使用 HTTPS 基础地址，仅本机可使用 HTTP。地址中不能含账号、参数或片段。";
  if (needsKey) return "服务地址已变更，请填写新密钥或勾选清除已存密钥。";
  if (
    draft.apiKey &&
    (!/^[!-~]+$/.test(draft.apiKey.trim()) || draft.apiKey.trim().length > 4096)
  ) {
    return "密钥只能包含可见的英文字符、数字和符号，中间不能有空格。";
  }
  if (draft.apiKey && draft.clearKey) return "请先取消清除密钥，再填写新密钥。";
  if (Array.from(draft.model.trim()).length > 256) return "模型名称最多 256 个字符。";
  if (!positive(draft.maxLength, TITLE_MAX_LENGTH)) return "标题长度上限需为 1 至 250 的整数。";
  if (!positive(draft.batchLimit, MAX_BATCH)) return "每批请求上限需为 1 至 50 的整数。";
  if (!draft.prompt.trim() || Array.from(draft.prompt).length > MAX_PROMPT) {
    return "提示词需填写 1 至 4000 个字符。";
  }
  return "";
}

export function titleSettingsActions(
  saved: TitleSettings,
  draft: TitleSettingsDraft,
): SettingsActions {
  const address = addressInfo(draft.baseUrl.trim());
  const changedAddress = base(draft.baseUrl) !== base(saved.baseUrl);
  const input: TitleSettingsInput = {
    baseUrl: base(draft.baseUrl),
    protocol: draft.protocol,
    model: draft.model.trim(),
    prompt: draft.prompt.trim(),
    maxLength: Number(draft.maxLength),
    batchLimit: Number(draft.batchLimit),
    ...(draft.clearKey
      ? { clearKey: true }
      : draft.apiKey.trim() && { apiKey: draft.apiKey.trim() }),
  };
  const changed =
    changedAddress ||
    input.protocol !== saved.protocol ||
    input.model !== saved.model ||
    input.prompt !== saved.prompt ||
    input.maxLength !== saved.maxLength ||
    input.batchLimit !== saved.batchLimit ||
    !!draft.apiKey ||
    draft.clearKey;
  const needsKey = changedAddress && saved.hasKey && !input.apiKey && !draft.clearKey;
  const issue = validate(draft, address.valid, needsKey);
  return {
    input,
    changed,
    changedAddress,
    local: address.local,
    issue,
    canSave: changed && !issue,
    canRead: !changed && !issue && (saved.hasKey || address.local),
  };
}

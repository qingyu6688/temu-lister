import type { ConnectionSettings, MiaoshouOptions, TemplateCheck, TemplateInput } from "@/types";

/** 连接测试只读取已保存的密钥。不能让新输入旁边显示旧密钥的测试结论。 */
export function connectionActions(
  saved: ConnectionSettings | null,
  appKey: string,
  appSecret: string,
): { changed: boolean; needsSecret: boolean; canSave: boolean; canTest: boolean } {
  const key = appKey.trim();
  const hasInput = !!appSecret.trim();
  const changed = key !== saved?.appKey || hasInput;
  const needsSecret = !saved?.hasSecret || key !== saved.appKey;
  return {
    changed,
    needsSecret,
    canSave: !!saved && changed && !!key && (!needsSecret || hasInput),
    canTest: !changed && !!key && !!saved?.hasSecret,
  };
}

/** 换过账号后仍可沿用模板字段，但必须重新确认发布目标。 */
export function hasTemplateTarget(options: MiaoshouOptions, template: TemplateInput): boolean {
  return (
    !!template.shopId &&
    !!template.site &&
    options.shops.some((shop) => shop.shopId === template.shopId) &&
    options.sites.some((site) => site.site === template.site)
  );
}

export interface TemplateDraft {
  input: TemplateInput;
  saved: boolean;
  needsTarget: boolean;
  result: TemplateCheck | null;
}

type TemplateAction =
  | { type: "load"; input: TemplateInput; options: MiaoshouOptions }
  | { type: "change"; fields: Partial<TemplateInput> }
  | { type: "save"; submitted: TemplateInput; stored: TemplateInput }
  | { type: "check"; submitted: TemplateInput; result: TemplateCheck | null };

/** 每次编辑都会生成新对象，旧请求的回执不能覆盖这次编辑。 */
export function updateTemplateDraft(state: TemplateDraft, action: TemplateAction): TemplateDraft {
  switch (action.type) {
    case "load": {
      const saved = hasTemplateTarget(action.options, action.input);
      const input = saved ? action.input : { ...action.input, shopId: "", site: "" };
      return { input, saved, needsTarget: !saved, result: null };
    }
    case "change":
      return { ...state, input: { ...state.input, ...action.fields }, saved: false, result: null };
    case "save":
      return action.submitted === state.input
        ? { input: action.stored, saved: true, needsTarget: false, result: null }
        : state;
    case "check":
      return state.saved && action.submitted === state.input
        ? { ...state, result: action.result }
        : state;
  }
}

import type { TitleSettings, TitleSettingsInput } from "@/types/titleSettings";

import { call } from "./client";

export const getTitleSettings = (): Promise<TitleSettings> =>
  call<TitleSettings>("titles.settings");

export const saveTitleSettings = (input: TitleSettingsInput): Promise<TitleSettings> =>
  call<TitleSettings>("titles.save", { ...input });

/** 只读取已保存地址的模型列表，不能带上尚未保存的密钥。 */
export const listTitleModels = (): Promise<string[]> => call<string[]>("titles.models");

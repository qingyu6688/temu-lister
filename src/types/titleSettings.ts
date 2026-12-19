export type TitleProtocol = "responses" | "chat";

interface TitleOptions {
  baseUrl: string;
  protocol: TitleProtocol;
  model: string;
  prompt: string;
  maxLength: number;
  batchLimit: number;
}

export interface TitleSettings extends TitleOptions {
  defaultPrompt: string;
  hasKey: boolean;
  ready: boolean;
}

export interface TitleSettingsInput extends TitleOptions {
  apiKey?: string;
  clearKey?: boolean;
}

export interface TitleSettingsDraft extends Omit<TitleOptions, "maxLength" | "batchLimit"> {
  apiKey: string;
  clearKey: boolean;
  maxLength: string;
  batchLimit: string;
}

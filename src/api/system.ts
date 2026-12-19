import { isTauri } from "@tauri-apps/api/core";
import { open, save } from "@tauri-apps/plugin-dialog";

import type { AppInfo, ConnectionSettings, EventItem, MiaoshouOptions } from "@/types";

import { call } from "./client";

export const getAppInfo = () => call<AppInfo>("app.info");
export const openDataDir = () => call<null>("app.openDataDir");
export const listEvents = () => call<EventItem[]>("events.list");

export const getConnection = () => call<ConnectionSettings>("connection.get");
export const saveConnection = (appKey: string, appSecret: string) =>
  call<ConnectionSettings>("connection.save", { appKey, appSecret });
/** 读取店铺和站点，并缓存在本机。 */
export const testConnection = () => call<MiaoshouOptions>("connection.test");
export const getMiaoshouOptions = () => call<MiaoshouOptions>("connection.options");

/** 浏览器里拿不到本地路径，调试时改用手动输入。 */
export const canPickFiles = isTauri();

export const pickFolder = (title: string) => open({ directory: true, title });

export const pickCsv = () =>
  open({ title: "选择标题 CSV", filters: [{ name: "CSV", extensions: ["csv"] }] });

export const pickSavePath = (defaultPath: string, extension: "json" | "csv") =>
  save({ defaultPath, filters: [{ name: extension.toUpperCase(), extensions: [extension] }] });

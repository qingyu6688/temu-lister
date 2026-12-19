/** Tauri 抛出的是字符串，fetch 抛出的是 Error，统一取出能展示的文字。 */
export function messageOf(error: unknown): string {
  if (typeof error === "string") return error;
  if (error instanceof Error) return error.message;
  return "操作失败，请重试";
}

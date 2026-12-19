import type { MaterialReview } from "@/types/materials";

import { call } from "./client";

export async function inspectMaterials(id: number): Promise<MaterialReview> {
  const review = await call<MaterialReview>("materials.inspect", { id });
  if (review?.id !== id || (review.canAccept && !review.token)) {
    throw new Error("素材核对结果与本款不符，请重新核对。");
  }
  return review;
}

/** 只显示后端从当前款式目录读取的缩略图，禁止浏览器请求外部地址。 */
export async function getMaterialThumbnail(
  id: number,
  token: string,
  name: string,
): Promise<string> {
  const source = await call<string>("materials.thumbnail", { id, token, name });
  if (!/^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(source)) {
    throw new Error("无法显示图片，请返回并重新核对。");
  }
  return source;
}

export async function acceptMaterials(id: number, token: string): Promise<{ version: number }> {
  const receipt = await call<{ version: number }>("materials.accept", { id, token });
  if (!Number.isSafeInteger(receipt?.version) || receipt.version < 1) {
    throw new Error("未收到有效的版本号，请重新核对本机记录。");
  }
  return receipt;
}

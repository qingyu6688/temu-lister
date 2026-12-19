import { beforeEach, expect, it, vi } from "vitest";

import { call } from "./client";
import { acceptMaterials, getMaterialThumbnail, inspectMaterials } from "./materials";

vi.mock("./client");
const rpc = vi.mocked(call);
beforeEach(() => {
  rpc.mockReset();
});

it("预览和采纳只传核对过的编号、凭据和文件名", async () => {
  const review = { id: 7, token: "review-7", canAccept: true };
  rpc
    .mockResolvedValueOnce(review)
    .mockResolvedValueOnce("data:image/webp;base64,AAAA")
    .mockResolvedValueOnce({ version: 2 });
  const { id, token } = await inspectMaterials(7);
  await expect(getMaterialThumbnail(id, token, "2.png")).resolves.toBe(
    "data:image/webp;base64,AAAA",
  );
  await expect(acceptMaterials(id, token)).resolves.toEqual({ version: 2 });
  expect(rpc.mock.calls).toEqual([
    ["materials.inspect", { id: 7 }],
    ["materials.thumbnail", { id, token, name: "2.png" }],
    ["materials.accept", { id, token }],
  ]);
});

it("错误商品或缺少采纳凭据时不继续", async () => {
  rpc.mockResolvedValueOnce({ id: 9 }).mockResolvedValueOnce({ id: 7, canAccept: true });
  await expect(inspectMaterials(7)).rejects.toThrow("重新核对");
  await expect(inspectMaterials(7)).rejects.toThrow("重新核对");
});

it.each(["https://example.invalid/file", "file:///image.png", "data:image/svg+xml;base64,AAAA"])(
  "预览拒绝外部或非位图来源 %#",
  async (source) => {
    rpc.mockResolvedValueOnce(source);
    await expect(getMaterialThumbnail(7, "review-7", "2.png")).rejects.toThrow("无法显示图片");
  },
);

it("缺少有效版本号不能判定为采纳成功，写入请求不重试", async () => {
  rpc.mockResolvedValueOnce({ version: 0 });
  await expect(acceptMaterials(7, "review-7")).rejects.toThrow("版本号");
  expect(rpc).toHaveBeenCalledTimes(1);
});

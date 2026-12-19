import { expect, it, vi } from "vitest";

import { call } from "./client";
import { clearThumbCache, getThumb } from "./images";

vi.mock("./client", () => ({ call: vi.fn() }));

it("开始查看新报告后，旧缩略图的迟到错误不清除本次图片", async () => {
  let rejectOld: ((reason: Error) => void) | undefined;
  const slow = new Promise<string>((_, reject) => {
    rejectOld = reject;
  });
  vi.mocked(call).mockReturnValueOnce(slow).mockResolvedValueOnce("新版图片");
  const first = getThumb("product", 1, "small");
  clearThumbCache();
  expect(await getThumb("product", 1, "small")).toBe("新版图片");
  rejectOld?.(new Error("旧图片读取失败"));
  await expect(first).rejects.toThrow("旧图片读取失败");
  expect(await getThumb("product", 1, "small")).toBe("新版图片");
  expect(call).toHaveBeenCalledTimes(2);
  clearThumbCache();
});

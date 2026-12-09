import { describe, expect, it, vi } from "vitest";
import { lazyPage } from "./lazyPage";

const Page = () => null;

describe("lazyPage", () => {
  it("downloads a page's chunk once, however often it is preloaded", async () => {
    const load = vi.fn(async () => ({ default: Page }));
    const p = lazyPage(load);
    await Promise.all([p.preload(), p.preload()]);
    await p.preload();
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("tries again after a failed download", async () => {
    const load = vi.fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ default: Page });
    const p = lazyPage(load);
    await expect(p.preload()).rejects.toThrow("offline");
    await expect(p.preload()).resolves.toEqual({ default: Page });
    expect(load).toHaveBeenCalledTimes(2);
  });
});

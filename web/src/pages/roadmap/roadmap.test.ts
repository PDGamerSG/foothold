import { describe, expect, it } from "vitest";
import { NAV } from "@/components/AppShell";
import { ROADMAP, STAGES } from "./roadmap";

describe("roadmap", () => {
  it("has every stage, none empty", () => {
    for (const s of STAGES) expect(ROADMAP[s.id].length).toBeGreaterThan(0);
  });

  it("links every shipped item to a page of the app", () => {
    const pages = new Set([...NAV.flatMap((g) => g.items.map((i) => i.href))]);
    for (const item of ROADMAP.shipped) {
      expect(item.href, item.title).toBeDefined();
      const ok = pages.has(item.href!) || item.href!.startsWith("https://github.com/PDGamerSG/foothold/");
      expect(ok, `${item.title} → ${item.href}`).toBe(true);
    }
  });

  it("does not link planned items, which are not built yet", () => {
    for (const item of [...ROADMAP.next, ...ROADMAP.later]) expect(item.href, item.title).toBeUndefined();
  });

  it("has unique titles", () => {
    const all = Object.values(ROADMAP).flat().map((i) => i.title);
    expect(new Set(all).size).toBe(all.length);
  });
});

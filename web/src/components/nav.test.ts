import { describe, expect, it } from "vitest";
import { NAV } from "./AppShell";
import { LINKS } from "./NavBar";

describe("navigation", () => {
  it("leads home to the landing page and the dashboard to /dashboard", () => {
    const items = NAV.flatMap((g) => g.items);
    expect(items[0]).toMatchObject({ href: "/", label: "Home" });
    expect(items.find((i) => i.label === "Live dashboard")?.href).toBe("/dashboard");
    expect(LINKS).toContainEqual(["/dashboard", "Live dashboard"]);
    expect(LINKS.map(([href]) => href as string)).not.toContain("/");
  });

  it("has no link to the old /story address", () => {
    const hrefs = [...NAV.flatMap((g) => g.items.map((i) => i.href)), ...LINKS.map(([h]) => h)];
    expect(hrefs.filter((h) => h.startsWith("/story"))).toEqual([]);
  });
});

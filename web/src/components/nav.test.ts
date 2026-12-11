import { describe, expect, it } from "vitest";
import { NAV } from "./AppShell";
import { DASHBOARD } from "./NavBar";

describe("navigation", () => {
  it("leaves Home out of the sidebar (its logo leads there) and leads the dashboard to /dashboard", () => {
    const items = NAV.flatMap((g) => g.items);
    expect(items.find((i) => i.href === "/")).toBeUndefined();
    expect(items.find((i) => i.label === "Live dashboard")?.href).toBe("/dashboard");
    expect(DASHBOARD).toBe("/dashboard");
  });

  it("has no link to the old /story address", () => {
    const hrefs = NAV.flatMap((g) => g.items.map((i) => i.href));
    expect(hrefs.filter((h) => h.startsWith("/story"))).toEqual([]);
  });
});

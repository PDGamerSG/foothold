import { describe, expect, it } from "vitest";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "./utils";

describe("cn", () => {
  it("keeps a type-scale size next to a text colour", () => {
    expect(cn("text-body-s text-ink-2", "text-snow")).toBe("text-body-s text-snow");
    expect(cn("text-heading-s", "text-ink-3")).toBe("text-heading-s text-ink-3");
  });
  it("still lets a later size replace an earlier one", () => {
    expect(cn("text-body-s", "text-heading-m")).toBe("text-heading-m");
  });
});

describe("buttonVariants", () => {
  it("lets the outline variant's border colour replace the base transparent border", () => {
    const c = buttonVariants({ variant: "outline", size: "lg" }).split(" ");
    expect(c).toContain("border-line-strong");
    expect(c).not.toContain("border-transparent");
  });
});

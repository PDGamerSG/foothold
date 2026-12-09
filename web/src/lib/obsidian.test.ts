import { describe, expect, it } from "vitest";
import { buildVault, noteNames, safeName } from "./obsidian";
import { crc32, zip } from "./zip";

const nodes = [
  { label: "Identity", key: "github:anyone", props: { key: "github:anyone", name: "Any GitHub user", foothold: true } },
  { label: "Job", key: "a/x:ci.yml#build", props: { key: "a/x:ci.yml#build", name: "ci.yml#build", repo: "a/x" } },
  { label: "Job", key: "a/y:ci.yml#build", props: { key: "a/y:ci.yml#build", name: "ci.yml#build", repo: "a/y" } },
  { label: "Credential", key: "c1", props: { key: "c1", name: "token" } },
  { label: "Credential", key: "c2", props: { key: "c2", name: "token" } },
  { label: "Resource", key: "secret:a/x:TOKEN", props: { key: "secret:a/x:TOKEN", name: "secret TOKEN", crown_jewel: true, path_json: "[1,2]", diff: "x\ny" } },
];
const rels = [
  { src: "github:anyone", type: "CAN_RUN_CODE_IN", dst: "a/x:ci.yml#build" },
  { src: "a/x:ci.yml#build", type: "ALLOWED", dst: "secret:a/x:TOKEN" },
  { src: "a/x:ci.yml#build", type: "ALLOWED", dst: "not-exported" },
];
const evidence = [{ key: "github:anyone", file: ".github/workflows/ci.yml", line: 3, excerpt: "on: pull_request_target" }];

describe("obsidian vault", () => {
  it("makes names safe for files and links", () => {
    expect(safeName("ci.yml#build")).toBe("ci.yml-build");
    expect(safeName("a/b: [c]")).toBe("a-b- -c");
    expect(safeName("///")).toBe("node");
    expect(safeName("x".repeat(200))).toHaveLength(80);
  });

  it("gives nodes that share a name distinct, stable note names", () => {
    const names = noteNames(nodes);
    expect(names.get("github:anyone")).toBe("Any GitHub user");
    const a = names.get("a/x:ci.yml#build");
    const b = names.get("a/y:ci.yml#build");
    expect(a).toBe("ci.yml-build (x)");
    expect(b).toBe("ci.yml-build (y)");
    const c1 = names.get("c1"), c2 = names.get("c2");
    expect(c1).not.toBe(c2);
    expect(c1).toMatch(/^token ~\w+$/);
    expect(noteNames(nodes).get("c1")).toBe(c1);
  });

  it("writes one note per node with links both ways, tags and evidence", () => {
    const files = buildVault(nodes, rels, evidence, { store: "test", source: "here", when: new Date("2026-12-09T00:00:00Z") });
    expect(files.map((f) => f.path)).toContain("README.md");
    expect(files).toHaveLength(nodes.length + 1);
    const anyone = files.find((f) => f.path === "Identity/Any GitHub user.md")!.text;
    expect(anyone).toContain("tags: [identity, foothold]");
    expect(anyone).toContain("CAN_RUN_CODE_IN → [[ci.yml-build (x)]]");
    expect(anyone).toContain("`.github/workflows/ci.yml:3`: on: pull_request_target");
    const secret = files.find((f) => f.path.startsWith("Resource/"))!.text;
    expect(secret).toContain("crown-jewel");
    expect(secret).toContain("## Linked from");
    expect(secret).not.toContain("path_json");
    expect(secret).toContain("## diff\n```\nx\ny\n```");
    const job = files.find((f) => f.text.includes("key: \"a/x:ci.yml#build\""))!.text;
    expect(job).not.toContain("not-exported");
  });
});

describe("zip", () => {
  it("computes the standard CRC-32", () => {
    expect(crc32(new TextEncoder().encode("123456789"))).toBe(0xcbf43926);
  });

  it("writes local headers, a central directory and an end record", () => {
    const bytes = zip([{ path: "a.md", text: "hi" }, { path: "dir/b.md", text: "é" }, { path: "a.md", text: "again" }]);
    const v = new DataView(bytes.buffer);
    expect(v.getUint32(0, true)).toBe(0x04034b50);
    const end = bytes.length - 22;
    expect(v.getUint32(end, true)).toBe(0x06054b50);
    expect(v.getUint16(end + 10, true)).toBe(2);
    const cdOffset = v.getUint32(end + 16, true);
    expect(v.getUint32(cdOffset, true)).toBe(0x02014b50);
  });
});

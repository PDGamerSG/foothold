import { DownloadIcon, LoaderCircleIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { saveBytes } from "@/lib/download";
import { DATABASES, LiveError, runCypher, type Database } from "@/lib/live";
import { buildVault, VAULT_CYPHER, type VaultEvidence, type VaultNode, type VaultRel } from "@/lib/obsidian";
import { WORKSPACES } from "@/lib/workspace";
import { zip } from "@/lib/zip";

/**
 * Downloads the hosted graph as an Obsidian vault: three read-only Cypher statements, one note per node, wikilinks for
 * relationships. Built in the browser; nothing is stored anywhere.
 */
export function ObsidianExport({ db, className }: { db: Database; className?: string }) {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const opts = { db, timeoutMs: 30000 };
      const nodes = await runCypher(VAULT_CYPHER.nodes, {}, opts);
      const rels = await runCypher(VAULT_CYPHER.rels, {}, opts);
      const ev = await runCypher(VAULT_CYPHER.evidence, {}, opts);
      const files = buildVault(
        nodes.rows.map(([label, key, props]) => ({ label: String(label), key: String(key), props: (props ?? {}) as unknown as Record<string, unknown> }) satisfies VaultNode),
        rels.rows.map(([src, type, dst]) => ({ src: String(src), type: String(type), dst: String(dst) }) satisfies VaultRel),
        ev.rows.map(([key, file, line, excerpt]) => ({ key: String(key), file: String(file ?? ""), line: typeof line === "number" ? line : null, excerpt: String(excerpt ?? "") }) satisfies VaultEvidence),
        { store: WORKSPACES[db].label, source: `${DATABASES[db].store} on the hosted Relate store`, when: new Date() },
      );
      saveBytes(zip(files), `foothold-${db}-obsidian.zip`);
      toast.success(`Exported ${files.length - 1} notes. Unzip, then open the folder as an Obsidian vault.`);
    } catch (e) {
      toast.error(e instanceof LiveError ? e.message : "The export did not finish. Try again in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button variant="outline" onClick={run} disabled={busy} className={className}>
      {busy ? <LoaderCircleIcon className="animate-spin motion-reduce:animate-none" /> : <DownloadIcon />}
      {busy ? "Exporting…" : "Download for Obsidian (.zip)"}
    </Button>
  );
}

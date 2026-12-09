import { DownloadIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { saveText } from "@/lib/download";

/** Download what the page shows as a file (a Markdown brief, a SARIF log). `build` runs on click, not on render. */
export function ExportButton({ label, filename, build, type = "text/markdown", disabled = false }: {
  label: string; filename: string; build: () => string; type?: string; disabled?: boolean;
}) {
  return (
    <Button variant="outline" size="sm" disabled={disabled} onClick={() => saveText(build(), filename, `${type};charset=utf-8`)}>
      <DownloadIcon />
      {label}
    </Button>
  );
}

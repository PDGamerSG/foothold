import { CopyIcon } from "lucide-react";
import { toast } from "sonner";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Copies text and says so in a toast. navigator.clipboard is missing outside secure contexts: that fails like a refused write. */
export function CopyButton({ text, what, label, className }: { text: string; what: string; label?: string; className?: string }) {
  const copy = () => (navigator.clipboard?.writeText(text) ?? Promise.reject(new Error("No clipboard")))
    .then(() => toast.success(`${what} copied`), () => toast.error("Copy failed: select the text and copy it"));
  return label ? (
    <Button variant="outline" size="sm" onClick={copy} className={className}><CopyIcon data-icon="inline-start" />{label}</Button>
  ) : (
    <Button variant="outline" size="icon-sm" onClick={copy} className={className} aria-label={`Copy ${what.toLowerCase()}`} title={`Copy ${what.toLowerCase()}`}>
      <CopyIcon />
    </Button>
  );
}

/** A code block with its copy button in the top right corner; the code keeps clear of the button. */
export function CopyableCode({ code, lang, what, copyText, className }: {
  code: string; lang: "diff" | "cypher" | "bash" | "json"; what: string; copyText?: string; className?: string;
}) {
  return (
    <div className="relative min-w-0">
      <CodeBlock code={code} lang={lang} className={cn("[&_pre]:pr-14", className)} />
      <CopyButton text={copyText ?? code} what={what} className="absolute top-1.5 right-1.5" />
    </div>
  );
}

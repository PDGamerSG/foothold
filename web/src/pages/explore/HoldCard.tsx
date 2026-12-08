import { Html } from "@react-three/drei";
import { useRef } from "react";
import type { GraphNode } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { Layout } from "@/scene/layout";

/** What a hold is, in a few words, from its label and key. */
export function kindOf(n: GraphNode): string {
  switch (n.label) {
    case "Principal": return n.key.includes(":role/") ? "IAM role" : n.key.includes(":user/") ? "IAM user" : "Principal";
    case "Resource": return n.key.startsWith("arn:aws:s3") ? "S3 bucket" : n.key.includes(":secretsmanager:") ? "Secret" : "Resource";
    case "Job": return "CI job";
    case "McpServer": return "MCP server";
    case "Identity": return n.foothold ? "Foothold" : "Identity";
    default: return n.label;
  }
}

export interface HoldInfo { node: GraphNode; ledge: number; total: number; choke: number | null; onRoute: boolean }

/**
 * The hover card beside a hold: a DOM overlay positioned from the hold's projected position.
 * It stays mounted and only hides, because drei's Html unmounts its own React root synchronously,
 * which React reports as an error when that happens inside a render.
 */
export function HoldCard({ layout, info }: { layout: Layout; info: HoldInfo | null }) {
  const last = useRef<HoldInfo | null>(null);
  if (info) last.current = info;
  const shown = last.current;
  const position = (shown && layout.nodes.get(shown.node.key)?.position) || [0, 0, 0];
  return (
    <Html position={position} zIndexRange={[20, 0]} style={{ pointerEvents: "none" }}>
      {shown && (
        <div
          aria-hidden={!info}
          className={cn(
            "w-max max-w-80 -translate-y-1/2 translate-x-4 rounded-md border bg-panel/90 px-3 py-2.5 shadow-lg backdrop-blur-md transition-opacity duration-150",
            shown.onRoute ? "border-rope" : "border-line-strong",
            info ? "opacity-100" : "opacity-0",
          )}
        >
          <p className="label text-ink-3">{kindOf(shown.node)} · L{shown.ledge} {shown.node.layer}</p>
          <p className="mt-0.5 text-heading-s text-snow">{shown.node.name}</p>
          <p className="mt-1 text-body-s text-ink-2">
            {shown.node.routes} of {shown.total} {shown.node.routes === 1 ? "route passes" : "routes pass"} here
            {shown.choke ? ` · choke point #${shown.choke}` : ""}
          </p>
        </div>
      )}
    </Html>
  );
}

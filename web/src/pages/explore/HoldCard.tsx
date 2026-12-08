import { Html } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useRef } from "react";
import * as THREE from "three";
import type { GraphNode } from "@/lib/types";
import { cn } from "@/lib/utils";
import { layerName } from "@/lib/words";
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

/** `count` routes of `total` pass through the hold (findingsThrough); `choke` is its rank by that count, if any. */
export interface HoldInfo { node: GraphNode; ledge: number; count: number; total: number; choke: number | null; onRoute: boolean }

const CARD = 300; // px: room the card needs beside a hold (it is at most 320 wide, usually less)

/**
 * The hover card beside a hold: a DOM overlay positioned from the hold's projected position.
 * `inset` is the room the side panels take, in px, so the card opens where it stays in sight.
 * It stays mounted and only hides, because drei's Html unmounts its own React root synchronously,
 * which React reports as an error when that happens inside a render.
 */
export function HoldCard({ layout, info, chalk = false, inset = [0, 0] }: {
  layout: Layout; info: HoldInfo | null; chalk?: boolean; inset?: [number, number];
}) {
  const last = useRef<HoldInfo | null>(null);
  if (info) last.current = info;
  const shown = last.current;
  const position = (shown && layout.nodes.get(shown.node.key)?.position) || [0, 0, 0];
  // Beside the hold where there is room between the panels, else above it.
  const camera = useThree((s) => s.camera);
  const width = useThree((s) => s.size.width);
  const x = ((new THREE.Vector3(...position).project(camera).x + 1) / 2) * width;
  const side = width - inset[1] - x - 16 >= CARD ? "right" : x - inset[0] - 16 >= CARD ? "left" : "above";
  return (
    <Html position={position} zIndexRange={[20, 0]} style={{ pointerEvents: "none" }}>
      {shown && (
        <div
          aria-hidden={!info}
          className={cn(
            "surface-float w-max max-w-80 rounded-md px-3 py-2.5 transition-opacity duration-150",
            side === "right" && "translate-x-4 -translate-y-1/2",
            side === "left" && "-translate-x-[calc(100%+1rem)] -translate-y-1/2",
            side === "above" && "-translate-x-1/2 -translate-y-[calc(100%+1rem)]",
            !shown.onRoute ? "" : chalk ? "border-chalk!" : "border-rope!",
            info ? "opacity-100" : "opacity-0",
          )}
        >
          <p className="label flex gap-2 text-ink-3"><span className="text-ink-2">{kindOf(shown.node)}</span>L{shown.ledge} {layerName(shown.node.layer)}</p>
          <p className="mt-0.5 text-heading-s wrap-anywhere text-snow">{shown.node.name}</p>
          <p className="mt-1 text-body-s text-ink-2">
            {shown.count} of {shown.total} {shown.total === 1 ? "route passes" : "routes pass"} here
            {shown.count > 0 && shown.choke ? `, choke point #${shown.choke}` : ""}
          </p>
        </div>
      )}
    </Html>
  );
}

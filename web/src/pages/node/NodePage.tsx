import { useState } from "react";
import { useLocation, useParams } from "wouter";
import { AppShell } from "@/components/AppShell";
import { decodeKey, keyFromPath, shorten } from "@/lib/node";
import { Footer } from "@/pages/landing/sections/Footer";
import { NodeDetail } from "./NodeDetail";
import { NodeList } from "./NodeList";
import { useNodeDb } from "./parts";

/**
 * /node lists every keyed node in the store; /node/:key shows one node. Keys hold ":", "/", "@" and "#", so links
 * encode the key as one path segment (nodeHref) and this page decodes it. `?db=` picks the store.
 */
export default function NodePage() {
  const params = useParams<{ key?: string }>();
  useLocation(); // re-render on every move, then read the raw address: the router's copy has %25 already decoded
  const key = keyFromPath(window.location.pathname) ?? decodeKey(params.key);
  const db = useNodeDb();
  const [name, setName] = useState("");
  return (
    <AppShell title={key ? (name ? `Node: ${shorten(name, 60)}` : "Node") : "Node lookup"}>
      <div className={key ? "mx-auto max-w-6xl space-y-6 px-6 py-10 md:px-10" : "mx-auto max-w-6xl space-y-10 px-6 py-12 md:px-10"}>
        {key ? <NodeDetail key={`${db}\u0000${key}`} nodeKey={key} db={db} onName={setName} /> : <NodeList key={db} db={db} />}
      </div>
      <Footer />
    </AppShell>
  );
}

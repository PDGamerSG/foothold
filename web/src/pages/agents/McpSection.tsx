import { useEffect, useState } from "react";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  AGENTS, EXAMPLE_QUESTIONS, FOOTHOLD_TOOLS, listTools, MCP_SERVERS, mcpAddCommands, mcpConfigFile, mcpUrl, RELATE_TOOLS,
  type AgentId, type McpClient, type McpTool,
} from "@/lib/agents";
import { cn } from "@/lib/utils";
import { CopyableCode, CopyButton } from "./CopyButton";

type Listed = { status: "loading" | "live" | "offline"; tools: McpTool[] };

/** Foothold's tools as the server lists them now (tools/list), or the list last checked when it does not answer. */
function useFootholdTools(): Listed {
  const [state, setState] = useState<Listed>({ status: "loading", tools: FOOTHOLD_TOOLS });
  useEffect(() => {
    const ctl = new AbortController();
    listTools("/foothold/mcp", { signal: ctl.signal })
      .then((tools) => !ctl.signal.aborted && setState({ status: "live", tools }))
      .catch(() => !ctl.signal.aborted && setState({ status: "offline", tools: FOOTHOLD_TOOLS }));
    return () => ctl.abort();
  }, []);
  return state;
}

function ToolList({ tools }: { tools: McpTool[] }) {
  return (
    <ul className="divide-y divide-line/60">
      {tools.map((t) => (
        <li key={t.name} className="py-2">
          <p className="font-mono text-code wrap-anywhere text-snow">
            {t.name}<span className="text-ink-3">({t.args.join(", ")})</span>
          </p>
          <p className="text-body-s text-ink-2">{t.line}</p>
        </li>
      ))}
    </ul>
  );
}

function ListedChip({ status }: { status: Listed["status"] }) {
  const s = {
    live: ["bg-lichen", "text-lichen", "Listed just now by the server"],
    loading: ["bg-ink-3 animate-pulse", "text-ink-3", "Asking the server…"],
    offline: ["bg-chalk", "text-chalk", "Server not answering: the list as last checked"],
  }[status];
  return <span className={cn("label inline-flex items-center gap-1.5", s[1])}><span aria-hidden className={cn("size-1.5 rounded-full", s[0])} />{s[2]}</span>;
}

const CLIENTS: { id: McpClient; label: string }[] = [
  { id: "claude", label: AGENTS.claude.label }, { id: "codex", label: AGENTS.codex.label },
  { id: "gemini", label: AGENTS.gemini.label }, { id: "json", label: "Other clients" },
];

export function McpSection({ agent }: { agent: AgentId }) {
  const listed = useFootholdTools();
  const [client, setClient] = useState<McpClient>(agent);
  useEffect(() => setClient(agent), [agent]);
  const cmds = mcpAddCommands(client);
  const file = mcpConfigFile(client);
  const graph = MCP_SERVERS.filter((s) => s.tools === "relate");
  const tools = MCP_SERVERS.find((s) => s.tools === "foothold")!;

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="mcp-graph" className="surface space-y-3 rounded-lg p-4 md:p-5">
          <div className="space-y-1">
            <h3 id="mcp-graph" className="text-heading-s text-snow">The graph itself, read-only</h3>
            <p className="text-body-s text-ink-3">
              Relate's own MCP server on the stored graph. The agent writes Cypher, the graph query language, and gets rows back.
              Every write is refused, and a statement gets at most 10 seconds.
            </p>
          </div>
          <ul className="space-y-2">
            {graph.map((s) => (
              <li key={s.name} className="rounded-md border border-line px-3 py-2">
                <p className="text-body-s text-snow">{s.name} <span className="text-ink-3">· {s.what.replace("Relate's own MCP server on the ", "")}</span></p>
                <p className="font-mono text-code break-all text-ink-2">{mcpUrl(s)}</p>
              </li>
            ))}
          </ul>
          <ToolList tools={RELATE_TOOLS} />
        </section>
        <section aria-labelledby="mcp-tools" className="surface space-y-3 rounded-lg p-4 md:p-5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="mcp-tools" className="text-heading-s text-snow">Foothold's own tools</h3>
              <ListedChip status={listed.status} />
            </div>
            <p className="text-body-s text-ink-3">
              Security questions without Cypher, answered from the Acme scan, including the same edit check as the hook. All of them
              only read.
            </p>
          </div>
          <div className="rounded-md border border-line px-3 py-2">
            <p className="text-body-s text-snow">{tools.name}</p>
            <p className="font-mono text-code break-all text-ink-2">{mcpUrl(tools)}</p>
          </div>
          <ToolList tools={listed.tools} />
        </section>
      </div>

      <section aria-labelledby="mcp-add" className="surface space-y-4 rounded-lg p-4 md:p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <h3 id="mcp-add" className="text-heading-m text-snow">Add the servers</h3>
            <p className="text-body-s text-ink-3">No install and no key: they run on the hosted endpoint over streamable HTTP. Add one, two or all three.</p>
          </div>
          <div className="max-w-full overflow-x-auto">
            <Tabs value={client} onValueChange={(v) => setClient(v as McpClient)}>
              <TabsList variant="line" className="flex-wrap gap-x-4 gap-y-2 group-data-horizontal/tabs:h-auto" aria-label="MCP client">
                {CLIENTS.map((c) => <TabsTrigger key={c.id} value={c.id}>{c.label}</TabsTrigger>)}
              </TabsList>
            </Tabs>
          </div>
        </div>
        <div className="space-y-4">
          {cmds && (
            <div className="min-w-0 space-y-2">
              <p className="text-body-s text-ink-3">From a terminal</p>
              <CopyableCode code={cmds} copyText={cmds.split("\n").filter((l) => !l.startsWith("#")).join("\n")} lang="bash" what="Commands" />
            </div>
          )}
          <div className="min-w-0 space-y-2">
            <p className="text-body-s text-ink-3">{cmds ? "Or in" : "In"} <code className="font-mono text-code text-snow">{file.file}</code></p>
            <CopyableCode code={file.text} lang={file.lang} what="Configuration" />
          </div>
        </div>
      </section>

      <section aria-labelledby="mcp-ask" className="space-y-3">
        <h3 id="mcp-ask" className="text-heading-m text-snow">Then ask in plain words</h3>
        <ul className="grid gap-3 md:grid-cols-2">
          {EXAMPLE_QUESTIONS.map((q) => (
            <li key={q.question} className="surface flex flex-col justify-between gap-3 rounded-lg p-4">
              <div className="flex items-start justify-between gap-3">
                <p className="min-w-0 text-body-m text-snow">“{q.question}”</p>
                <CopyButton text={q.question} what="Question" className="shrink-0" />
              </div>
              <p className="text-body-s text-ink-3">
                The agent calls <span className="font-mono text-code text-ink-2">{q.tool}</span> on <span className="font-mono text-code text-ink-2">{q.server}</span>
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

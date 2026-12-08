import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { loadSiteData } from "./data";
import type { Massif } from "@/scene/massif";
import type { SiteData } from "./types";

interface Site { data: SiteData; massif: Massif | null }
const Ctx = createContext<Site | null>(null);

export function useSite(): Site {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSite outside DataProvider");
  return v;
}

type State = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; site: Site };

export function DataProvider({ children, loadMassif }: { children: ReactNode; loadMassif?: () => Promise<Massif> }) {
  const [state, setState] = useState<State>({ status: "loading" });
  useEffect(() => {
    let live = true;
    Promise.all([loadSiteData(), loadMassif ? loadMassif().catch(() => null) : Promise.resolve(null)])
      .then(([data, massif]) => live && setState({ status: "ready", site: { data, massif } }))
      .catch((e: unknown) => live && setState({ status: "error", message: e instanceof Error ? e.message : String(e) }));
    return () => { live = false; };
  }, [loadMassif]);

  if (state.status === "loading") {
    return <div className="grid h-full place-items-center text-body-s text-ink-3" role="status">Loading the Acme scan…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="grid h-full place-items-center p-8 text-center">
        <div className="max-w-md space-y-3">
          <p className="text-heading-m">The scan data did not load.</p>
          <p className="text-body-s text-ink-3">{state.message}</p>
          <a className="text-body-m text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow" href="/report.html">Open the static scan report instead</a>
        </div>
      </div>
    );
  }
  return <Ctx.Provider value={state.site}>{children}</Ctx.Provider>;
}

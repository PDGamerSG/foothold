import { Component, type ReactNode } from "react";
import { buttonVariants } from "@/components/ui/button";

export class AppErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main role="alert" className="grid min-h-full place-content-center gap-4 bg-canvas p-8 text-center">
        <h1 className="font-display text-display-m text-snow">This page failed to load.</h1>
        <p className="text-body-m text-ink-2">Reload to try again, or open the offline report.</p>
        <div className="flex justify-center gap-3">
          <button type="button" onClick={() => window.location.reload()} className={buttonVariants()}>
            Reload
          </button>
          <a href="/report.html" className={buttonVariants({ variant: "outline" })}>
            Open report
          </a>
        </div>
      </main>
    );
  }
}

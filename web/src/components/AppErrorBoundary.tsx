import { Component, type ReactNode } from "react";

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
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-md bg-rope px-4 py-2 text-body-s font-medium text-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rope"
          >
            Reload
          </button>
          <a
            href="/report.html"
            className="rounded-md border border-line-strong px-4 py-2 text-body-s text-snow focus-visible:outline-2 focus-visible:outline-rope"
          >
            Open report
          </a>
        </div>
      </main>
    );
  }
}

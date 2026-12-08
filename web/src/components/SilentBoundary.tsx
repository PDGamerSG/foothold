import { Component, type ReactNode } from "react";

/**
 * Renders nothing in place of children that threw (a 3D chunk, model or WebGL context that failed), so the poster
 * and the rest of the page stay. `onError` lets the owner fall back, for example to the flat view.
 */
export class SilentBoundary extends Component<{ children: ReactNode; onError?: (error: unknown) => void }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.warn("The 3D scene failed; keeping the poster.", error);
    this.props.onError?.(error);
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

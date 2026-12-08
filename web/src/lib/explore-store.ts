import { create } from "zustand";
import { DEFAULT_URL, type ExploreUrl } from "./url-state";

export interface ExploreState extends ExploreUrl {
  hovered: string | null;
  set(p: Partial<ExploreUrl>): void;
  select(route: string | null): void;
  step(delta: number, hops: number): void;
  hover(key: string | null): void;
}

export const useExplore = create<ExploreState>()((set) => ({
  ...DEFAULT_URL,
  hovered: null,
  set: (p) => set(p),
  select: (route) => set({ route, pitch: 0, cut: false }),
  step: (delta, hops) => set((s) => ({ pitch: Math.max(0, Math.min(hops - 1, s.pitch + delta)) })),
  hover: (hovered) => set({ hovered }),
}));

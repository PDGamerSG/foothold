import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
/** Progress ref for the cut: 0 → 1 over 0.9 s when enabled, back when disabled. Use inside the Canvas. */
export function useCut(enabled: boolean, reduced: boolean): { current: number } {
  const p = useRef({ current: enabled ? 1 : 0 }).current;
  useFrame((state, delta) => {
    const target = enabled ? 1 : 0;
    if (reduced) { p.current = target; return; }
    if (p.current === target) return;
    p.current = target > p.current ? Math.min(1, p.current + delta / 0.9) : Math.max(0, p.current - delta / 0.6);
    state.invalidate();
  });
  return p;
}

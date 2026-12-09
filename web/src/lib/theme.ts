import { useSyncExternalStore } from "react";

/**
 * Colour theme. Light is the default; dark is opt-in and remembered in localStorage. The theme is a `dark` class on
 * <html> (styles/index.css overrides the palette tokens under `.dark`).
 */
export type Theme = "light" | "dark";

const KEY = "foothold-theme";
const listeners = new Set<() => void>();

function read(): Theme {
  try {
    return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

function apply(t: Theme) {
  document.documentElement.classList.toggle("dark", t === "dark");
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? "#15120f" : "#f6f4f0");
}

let current: Theme = typeof window === "undefined" ? "light" : read();

/** Applies the saved theme before the first render (main.tsx). */
export function initTheme() {
  apply(current);
}

export function setTheme(t: Theme) {
  current = t;
  try {
    localStorage.setItem(KEY, t);
  } catch {
    // Private mode: the choice lasts for this page only.
  }
  apply(t);
  listeners.forEach((l) => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const t = useSyncExternalStore(subscribe, () => current, () => "light" as Theme);
  return [t, setTheme];
}

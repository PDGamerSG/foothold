import { useCallback, useState, type Dispatch, type SetStateAction } from "react";

/**
 * useState that survives leaving the page and coming back in the same tab (session storage), so a filter, a tab or a
 * half-written query is still there after a visit to another page or the Back button.
 */
export function useSessionState<T>(key: string, initial: T): [T, Dispatch<SetStateAction<T>>] {
  const storageKey = `foothold.${key}`;
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = sessionStorage.getItem(storageKey);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback<Dispatch<SetStateAction<T>>>((next) => {
    setValue((prev) => {
      const v = typeof next === "function" ? (next as (p: T) => T)(prev) : next;
      try { sessionStorage.setItem(storageKey, JSON.stringify(v)); } catch { /* storage blocked: lasts for this visit */ }
      return v;
    });
  }, [storageKey]);
  return [value, set];
}

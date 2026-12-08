/**
 * Whether the browser can give us a WebGL 2 context. For testing the fallbacks, `?nowebgl=1` in the URL makes this
 * return false, as a browser without WebGL would: the landing keeps its posters and the explorer opens in Flat view.
 */
export function hasWebGL2(): boolean {
  try {
    if (new URLSearchParams(window.location.search).has("nowebgl")) return false;
    const c = document.createElement("canvas");
    return !!c.getContext("webgl2");
  } catch {
    return false;
  }
}

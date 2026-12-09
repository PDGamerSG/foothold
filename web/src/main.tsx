import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/index.css";
import App from "./App";
import { initTheme } from "./lib/theme";

initTheme();

// A stale chunk after a redeploy: reload once, never in a loop.
window.addEventListener("vite:preloadError", () => {
  if (sessionStorage.getItem("preload-reloaded")) return;
  sessionStorage.setItem("preload-reloaded", "1");
  window.location.reload();
});

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);

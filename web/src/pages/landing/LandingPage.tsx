import { lazy, Suspense, useEffect, useMemo } from "react";
import { NavBar } from "@/components/NavBar";
import { useSidebar } from "@/components/ui/sidebar";
import { useSite } from "@/lib/DataProvider";
import { SilentBoundary } from "@/components/SilentBoundary";
import { useReducedMotion } from "@/lib/motion";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { hasWebGL2 } from "@/scene/webgl";
import { useTheme } from "@/lib/theme";
import { posterFocus, posterSrc } from "./poster";
import { Footer } from "./sections/Footer";
import { Hero } from "./sections/Hero";
import { LiveSection } from "./sections/LiveSection";
import { PullRequest } from "./sections/PullRequest";
import { useBeatSnap, useScrollBeat } from "./useScrollBeat";

// three.js and the scene load as their own chunk, after the poster (the first paint) is on screen.
const LandingScene = lazy(() => import("./LandingScene"));

export default function Page() {
  const { data } = useSite();
  const beat = useScrollBeat();
  const snap = useBeatSnap(beat);
  const reduced = useReducedMotion();
  const webgl = useMemo(() => hasWebGL2(), []);
  const wide = useMediaQuery("(min-width: 768px)");
  const [theme] = useTheme();
  // The app's sidebar sits on the left here too; the fixed scene and bar start where it ends.
  const { state, isMobile } = useSidebar();
  const left = { left: isMobile ? 0 : state === "expanded" ? "var(--sidebar-width)" : "var(--sidebar-width-icon)" };

  // A link to /#start from another page lands before the sections exist; scroll once they do.
  useEffect(() => {
    if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, []);

  return (
    <>
      {/* One fixed scene behind normal page scroll. Under 768 px it sits behind the copy at 45%, massif centred. */}
      <div className="fixed inset-0 z-0 overflow-hidden opacity-45 transition-[left] duration-200 ease-linear md:opacity-100" style={left}>
        <img
          src={posterSrc("hero", theme)} alt="" aria-hidden className="absolute inset-0 h-full w-full object-cover"
          style={{ objectPosition: `${posterFocus(wide) * 100}% 50%` }}
        />
        {/* A 3D chunk, model or context that fails leaves the poster and the page as they are. */}
        {webgl && (
          <SilentBoundary>
            <Suspense fallback={null}>
              <LandingScene beat={beat} cutOn={snap.cut} index={snap.index} reduced={reduced} />
            </Suspense>
          </SilentBoundary>
        )}
      </div>
      <div className="fixed inset-x-0 top-0 z-30 bg-linear-to-b from-canvas via-canvas/70 to-transparent pb-4 transition-[left] duration-200 ease-linear" style={left}>
        <NavBar withSidebar />
      </div>
      <main className="relative z-10">
        {/* Three sections: what it is, the live graph, how to run it. The longer story is on How it works. */}
        <Hero data={data} />
        <LiveSection data={data} />
        <PullRequest data={data} />
      </main>
      <div className="relative z-10">
        <Footer />
      </div>
    </>
  );
}

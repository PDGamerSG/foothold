import { lazy, Suspense, useEffect, useMemo } from "react";
import { NavBar } from "@/components/NavBar";
import { useSite } from "@/lib/DataProvider";
import { findingById } from "@/lib/data";
import { SilentBoundary } from "@/components/SilentBoundary";
import { useReducedMotion } from "@/lib/motion";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { hasWebGL2 } from "@/scene/webgl";
import { HERO_ROUTE } from "./copy";
import { HERO_POSTER, posterFocus } from "./poster";
import { Face } from "./sections/Face";
import { Footer } from "./sections/Footer";
import { Hero } from "./sections/Hero";
import { OneRoute } from "./sections/OneRoute";
import { PullRequest } from "./sections/PullRequest";
import { TheCut } from "./sections/TheCut";
import { ThePlan } from "./sections/ThePlan";
import { useBeatSnap, useScrollBeat } from "./useScrollBeat";

// three.js and the scene load as their own chunk, after the poster (the first paint) is on screen.
const LandingScene = lazy(() => import("./LandingScene"));

export default function Page() {
  const { data } = useSite();
  const finding = findingById(data, HERO_ROUTE);
  const beat = useScrollBeat();
  const snap = useBeatSnap(beat);
  const reduced = useReducedMotion();
  const webgl = useMemo(() => hasWebGL2(), []);
  const wide = useMediaQuery("(min-width: 768px)");

  // A link to /#start from another page lands before the sections exist; scroll once they do.
  useEffect(() => {
    if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, []);

  return (
    <>
      {/* One fixed scene behind normal page scroll. Under 768 px it sits behind the copy at 45%, massif centred. */}
      <div className="fixed inset-0 z-0 overflow-hidden opacity-45 md:opacity-100">
        <img
          src={HERO_POSTER} alt="" aria-hidden className="absolute inset-0 h-full w-full object-cover"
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
      <div className="fixed inset-x-0 top-0 z-30 bg-linear-to-b from-canvas via-canvas/70 to-transparent pb-4">
        <NavBar />
      </div>
      <main className="relative z-10">
        <Hero data={data} />
        <Face data={data} />
        {finding && <OneRoute data={data} finding={finding} beat={snap.index} />}
        {finding && <TheCut data={data} finding={finding} cutOn={snap.cut} reduced={reduced} />}
        <ThePlan data={data} />
        <PullRequest data={data} />
      </main>
      <div className="relative z-10">
        <Footer />
      </div>
    </>
  );
}

import { lazy, Suspense } from "react";
import { Link, useLocation } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";

export const LINKS = [["/tour", "Start here"], ["/dashboard", "Live dashboard"], ["/repos", "Repositories"], ["/try", "Try a PR"], ["/explore", "Explore"], ["/how-it-works", "How it works"]] as const;
export const REPO = "https://github.com/PDGamerSG/foothold";

// Loaded only below 768 px, where the page links move into a menu.
const SmallMenu = lazy(() => import("./SmallMenu"));

export function NavBar({ className }: { className?: string }) {
  const [loc] = useLocation();
  const narrow = useMediaQuery("(max-width: 767px)");
  return (
    <header className={cn("relative z-20 flex h-16 items-center justify-between px-6 md:px-10", className)}>
      <Logo />
      <nav aria-label="Main" className="hidden gap-1 md:flex">
        {LINKS.map(([href, label]) => (
          <Link
            key={href} href={href} aria-current={loc === href ? "page" : undefined}
            className={cn(buttonVariants({ variant: "ghost", size: "sm" }), loc === href && "bg-snow/[0.05] text-snow")}
          >
            {label}
          </Link>
        ))}
        <Link href="/report" className={buttonVariants({ variant: "ghost", size: "sm" })}>Report</Link>
      </nav>
      <div className="flex items-center gap-2">
        <a href={REPO} className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "hidden md:inline-flex")}>GitHub</a>
        <a href="/#start" className={cn(buttonVariants({ variant: "outline", size: "sm" }), "hidden sm:inline-flex")}>Run in 60 seconds</a>
        {narrow && (
          <Suspense fallback={<span aria-hidden className="size-11" />}>
            <SmallMenu loc={loc} />
          </Suspense>
        )}
      </div>
    </header>
  );
}

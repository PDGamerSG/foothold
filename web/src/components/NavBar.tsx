import { Link, useLocation } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";

const LINKS = [["/explore", "Explore"], ["/plan", "Plan"], ["/queries", "Queries"]] as const;
export const REPO = "https://github.com/PDGamerSG/foothold";

export function NavBar({ className }: { className?: string }) {
  const [loc] = useLocation();
  return (
    <header className={cn("relative z-20 flex h-16 items-center justify-between px-6 md:px-10", className)}>
      <Logo />
      <nav aria-label="Main" className="hidden gap-7 md:flex">
        {LINKS.map(([href, label]) => (
          <Link key={href} href={href} className={cn("text-body-s text-ink-2 hover:text-snow", loc === href && "text-snow")}>{label}</Link>
        ))}
        <a href="/report.html" className="text-body-s text-ink-2 hover:text-snow">Report</a>
      </nav>
      <div className="flex items-center gap-2">
        <a href={REPO} className={buttonVariants({ variant: "ghost" })}>GitHub</a>
        <a href="/#start" className={cn(buttonVariants({ variant: "outline" }), "hidden sm:inline-flex")}>Run in 60 seconds</a>
      </div>
    </header>
  );
}

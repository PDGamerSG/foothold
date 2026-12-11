import { ArrowRightIcon } from "lucide-react";
import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { SidebarTrigger, useSidebar } from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";

export const REPO = "https://github.com/PDGamerSG/foothold";
/** Where the landing's one nav button goes: the app, whose sidebar holds every other page. */
export const DASHBOARD = "/dashboard";

/** The landing's bar: the logo, and one way into the app. Every other page is in the app's sidebar. */
export function NavBar({ className, withSidebar = false }: { className?: string; withSidebar?: boolean }) {
  return withSidebar ? <BarWithTrigger className={className} /> : <BarBody className={className} logo />;
}

/** With the sidebar open on a wide screen its header already shows the logo, so the bar leaves it out. */
function BarWithTrigger({ className }: { className?: string }) {
  const { state, isMobile } = useSidebar();
  return <BarBody className={className} trigger logo={isMobile || state === "collapsed"} />;
}

function BarBody({ className, trigger = false, logo }: { className?: string; trigger?: boolean; logo: boolean }) {
  return (
    <header className={cn("relative z-20 flex h-16 items-center justify-between gap-3 px-6 md:px-10", className)}>
      <span className="flex items-center gap-3">
        {trigger && <SidebarTrigger className="-ml-1" />}
        {logo && <Logo />}
      </span>
      <span className="flex items-center gap-2">
        <Link href="/repos/add" className={cn(buttonVariants({ size: "sm" }), "max-sm:hidden")}>Add your repository</Link>
        <Link href={DASHBOARD} className={buttonVariants({ variant: "outline", size: "sm" })}>
          Dashboard
          <ArrowRightIcon data-icon="inline-end" />
        </Link>
      </span>
    </header>
  );
}

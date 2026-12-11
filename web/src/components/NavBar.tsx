import { ArrowRightIcon } from "lucide-react";
import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";

export const REPO = "https://github.com/PDGamerSG/foothold";
/** Where the landing's one nav button goes: the app, whose sidebar holds every other page. */
export const DASHBOARD = "/dashboard";

/** The landing's bar: the logo, a way to add your own repository, and one way into the app. */
export function NavBar({ className }: { className?: string }) {
  return (
    <header className={cn("relative z-20 flex h-16 items-center justify-between gap-3 px-6 md:px-10", className)}>
      <Logo />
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

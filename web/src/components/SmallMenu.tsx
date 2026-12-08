import { MenuIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { LINKS, REPO } from "./NavBar";

/** The page links under a menu button, below 768 px. Its own chunk: the popover is not on the landing's first paint. */
export default function SmallMenu({ loc }: { loc: string }) {
  const [open, setOpen] = useState(false);
  const item = "flex h-11 items-center rounded-md px-3 text-body-m text-ink-2 transition-colors hover:bg-snow/[0.07] hover:text-snow";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger aria-label="Menu" className={buttonVariants({ variant: "ghost", size: "icon-lg" })}>
        <MenuIcon />
      </PopoverTrigger>
      <PopoverContent align="end" className="surface-float w-56 gap-0 rounded-lg p-1.5 ring-0">
        <nav aria-label="Main">
          {LINKS.map(([href, label]) => (
            <Link
              key={href} href={href} onClick={() => setOpen(false)} aria-current={loc === href ? "page" : undefined}
              className={cn(item, loc === href && "bg-snow/[0.05] text-snow")}
            >
              {label}
            </Link>
          ))}
          <Link href="/report" className={item} onClick={() => setOpen(false)}>Report</Link>
          <a href={REPO} className={item}>GitHub</a>
          <a href="/story#start" className={cn(item, "sm:hidden")} onClick={() => setOpen(false)}>Run in 60 seconds</a>
        </nav>
      </PopoverContent>
    </Popover>
  );
}

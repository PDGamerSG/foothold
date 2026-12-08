import { MenuIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { LINKS } from "./NavBar";

/** The page links under a menu button, below 768 px. Its own chunk: the popover is not on the landing's first paint. */
export default function SmallMenu({ loc }: { loc: string }) {
  const [open, setOpen] = useState(false);
  const item = "block rounded-sm px-3 py-2 text-body-m text-ink-2 hover:bg-raised hover:text-snow";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger aria-label="Menu" className={buttonVariants({ variant: "ghost", size: "icon" })}>
        <MenuIcon />
      </PopoverTrigger>
      <PopoverContent align="end" className="w-52 gap-0 rounded-lg border border-line-strong bg-panel p-1.5 ring-0">
        <nav aria-label="Main">
          {LINKS.map(([href, label]) => (
            <Link
              key={href} href={href} onClick={() => setOpen(false)} aria-current={loc === href ? "page" : undefined}
              className={cn(item, loc === href && "text-snow")}
            >
              {label}
            </Link>
          ))}
          <a href="/report.html" className={item}>Report</a>
          <a href="/#start" className={cn(item, "sm:hidden")} onClick={() => setOpen(false)}>Run in 60 seconds</a>
        </nav>
      </PopoverContent>
    </Popover>
  );
}

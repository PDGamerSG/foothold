import { Logo } from "@/components/Logo";
import { REPO } from "@/components/NavBar";
import { buttonVariants } from "@/components/ui/button";

const LINKS = [
  [REPO, "GitHub"],
  ["/report.html", "Scan report"],
  ["/fleet.html", "Fleet"],
  [`${REPO}/blob/main/docs/design.md`, "Design"],
] as const;

export function Footer() {
  return (
    <footer className="relative border-t border-line bg-canvas px-6 py-10 md:px-20">
      <div className="flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
        <div className="space-y-3">
          <Logo />
          <p className="text-body-s text-ink-3">
            Built for the Relate by Neo4j Hackathon 2026. Every name and account in the demo is fictional.
          </p>
        </div>
        <nav aria-label="Footer" className="-mx-3 flex flex-wrap gap-1">
          {LINKS.map(([href, label]) => (
            <a key={label} href={href} className={buttonVariants({ variant: "ghost", size: "sm" })}>{label}</a>
          ))}
        </nav>
      </div>
    </footer>
  );
}

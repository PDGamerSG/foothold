import { Link } from "wouter";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="grid min-h-full place-items-center px-6 text-center">
      <div className="space-y-5">
        <p className="text-body-s text-ink-3">Error 404, off route</p>
        <h1 className="font-display text-display-m text-snow md:text-display-l">This page does not exist.</h1>
        <Link href="/" className={buttonVariants({ variant: "outline", size: "lg" })}>Back to the home page</Link>
      </div>
    </main>
  );
}

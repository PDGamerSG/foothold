import { Link } from "wouter";
export default function NotFound() {
  return (
    <main className="grid min-h-full place-items-center text-center">
      <div className="space-y-4">
        <p className="label text-ink-3">404 · off route</p>
        <h1 className="font-display text-display-m">This ledge does not exist.</h1>
        <Link href="/" className="text-rope underline">Back to base camp</Link>
      </div>
    </main>
  );
}

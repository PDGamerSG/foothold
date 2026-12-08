import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/**
 * tailwind-merge with the type scale from styles/index.css. Without it, it reads `text-body-s` as a text colour and
 * drops it whenever a colour such as `text-snow` follows, so the element falls back to 16 px.
 */
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["display-xl", "display-l", "display-m", "heading-m", "heading-s", "body-l", "body-m", "body-s", "stat", "label", "code"],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

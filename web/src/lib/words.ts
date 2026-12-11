const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];

/** Whole numbers 0 to 12 as words ("five patches close twelve routes"); anything else stays in digits. */
export const numberWord = (n: number): string => (Number.isInteger(n) && n >= 0 && n < WORDS.length ? WORDS[n] : String(n));

export const plural = (n: number, one: string, many = `${one}s`): string => (n === 1 ? one : many);

export const capitalize = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);

const LAYER_NAMES: Record<string, string> = { identity: "Identity", agent: "Agents", ci: "CI", cloud: "Cloud", data: "Data" };

/** A graph layer as a ledge name ("ci" → "CI"), for labels in sentence case. */
export const layerName = (layer: string): string => LAYER_NAMES[layer] ?? capitalize(layer);

/** ", verified as one change", noting the patches that still need a manual input first. */
export function verifiedNote(verified: boolean, steps: { needs: string[] | null }[]): string {
  if (!verified) return "";
  const pending = steps.filter((s) => s.needs && s.needs.length > 0).length;
  if (!pending) return ", verified as one change";
  return `, verified as one change once ${numberWord(pending)} ${plural(pending, "patch gets its", "patches get their")} manual input`;
}

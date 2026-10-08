import type { HomepageResult } from "./api";

/** "homepageContent2" as the page names it. */
export function blockName(key: string) {
  return `Homepage block ${key.replace(/\D/g, "")}`;
}

/** What rewriting the front page's list did, in words. */
export function homepageWords(result: HomepageResult | null | undefined): string {
  if (!result) return "";
  if (result.error) return `The front page's list was not rewritten: ${result.error}`;
  if (result.off) return "The front page's list is switched off.";
  const n = result.articles?.length ?? 0;
  const where = result.block ? ` in ${blockName(result.block)}` : "";
  const cleared = result.cleared ? ` ${blockName(result.cleared)} was emptied.` : "";
  const gone = result.retired?.length
    ? ` Moved aside the saved copies of ${result.retired.join(", ")}, which World Anvil no longer has.`
    : "";
  return (result.changed
    ? `The front page now lists ${n} article${n === 1 ? "" : "s"}${where}.`
    : `The front page's list already showed the ${n} most recent.`) + cleared + gone;
}

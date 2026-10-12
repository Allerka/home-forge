import type { HomepageResult } from "./api";

/** "homepageContent2" as the page names it. */
export function blockName(key: string) {
  return `Homepage block ${key.replace(/\D/g, "")}`;
}

/** What the list is, named the same way everywhere it is mentioned. */
const LIST = "the Recent Articles list on the front page";

function retiredWords(result: HomepageResult): string {
  return result.retired?.length
    ? ` Moved aside the saved copies of ${result.retired.join(", ")}, which World Anvil no longer has.`
    : "";
}

/** What rewriting the front page's list did, in words, on the World page
 *  where it was asked for. */
export function homepageWords(result: HomepageResult | null | undefined): string {
  if (!result) return "";
  if (result.error) return `Could not update ${LIST}: ${result.error}`;
  if (result.off) return `${LIST[0].toUpperCase()}${LIST.slice(1)} is switched off.`;
  const n = result.articles?.length ?? 0;
  const where = result.block ? ` (${blockName(result.block)})` : "";
  const cleared = result.cleared ? ` ${blockName(result.cleared)} was emptied.` : "";
  return (result.changed
    ? `Updated ${LIST}${where}: it shows the ${n} most recent article${n === 1 ? "" : "s"}, listed below.`
    : `${LIST[0].toUpperCase()}${LIST.slice(1)} was already up to date.`)
    + cleared + retiredWords(result);
}

/** What a publish did to the front page's list, said beside the publish.
 *  Nothing when the list holds the same articles: nearly every publish puts
 *  the article just written at the top, and saying so after every push said
 *  nothing anybody needed. A failure is always said. */
export function homepageNews(result: HomepageResult | null | undefined): string {
  if (!result || result.off) return "";
  if (result.error) return homepageWords(result);
  const parts = [];
  if (result.added?.length) {
    parts.push(`${result.added.join(", ")} ${result.added.length === 1 ? "is" : "are"} now on it`);
  }
  if (result.dropped?.length) {
    parts.push(`${result.dropped.join(", ")} dropped off to make room`);
  }
  const said = parts.length
    ? `${LIST[0].toUpperCase()}${LIST.slice(1)} changed: ${parts.join("; ")}.`
    : "";
  return (said + retiredWords(result)).trim();
}

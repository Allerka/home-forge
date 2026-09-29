/**
 * Rows naming several articles: how the editor reads one into titles and
 * writes titles back, matching how the backend resolves them.
 */

/** The separators a row naming several articles is split on, in the order
 *  the backend tries them. */
const SEPARATORS = ["/", ";", ","];

/**
 * The articles a row names, read the way the backend reads it: whole if the
 * whole value is one title, otherwise split on the first separator whose
 * parts are all titles on offer, otherwise on the first one present.
 */
export function parseMany(value: string, options: string[]): string[] {
  const whole = value.trim();
  if (!whole) return [];
  if (options.includes(whole)) return [whole];
  const present = SEPARATORS.filter((sep) => whole.includes(sep));
  const split = (sep: string) =>
    whole.split(sep).map((p) => p.trim()).filter(Boolean);
  const known = present.find((sep) => split(sep).every((p) => options.includes(p)));
  if (known) return split(known);
  return present.length ? split(present[0]) : [whole];
}

/** Several titles as one row value. " / " is what the corpus uses; a title
 *  holding a slash itself (Druids/Druidism) makes it "; " instead, which the
 *  backend tries next. */
export function joinMany(titles: string[]): string {
  return titles.join(titles.some((t) => t.includes("/")) ? "; " : " / ");
}

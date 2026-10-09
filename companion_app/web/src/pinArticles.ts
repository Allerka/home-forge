import type { PinArticle } from "./api";

/**
 * The articles a map pin is offered to open.
 *
 * Places by default: a pin marks somewhere, and a list holding every person
 * and ethnicity in the world only buries the few that fit. "Every article"
 * widens it, for the odd pin on a nation, which is an Organization article.
 * The article a pin already opens, or was proposed from its title, is always
 * kept in the list, so a pin never looks unlinked because of the filter.
 */

export const PLACES = ["Location", "Settlement", "Landmark"];

export function offered(articles: PinArticle[], every: boolean, keep = ""): PinArticle[] {
  return every ? articles
    : articles.filter((a) => PLACES.includes(a.class) || (keep !== "" && a.id === keep));
}

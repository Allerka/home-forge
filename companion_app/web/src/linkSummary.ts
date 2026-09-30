import type { EntryRelated } from "./api";

/** A line saying what an entry is linked to, for the row when it is closed. */
export function linkSummary(related: EntryRelated): string {
  const parts: string[] = [];
  if (related.type) parts.push(related.type.title);
  for (const field of ["location", "species", "article"] as const) {
    if (related[field]) parts.push(related[field]!.title);
  }
  for (const field of ["characters", "organizations"] as const) {
    parts.push(...(related[field] ?? []).map((i) => i.title));
  }
  return parts.join(" · ");
}

import type { Entity } from "./api";

/** One line of the article list: a heading that folds, or an article. */
export type Row =
  | { kind: "head"; key: string; label: string; depth: number; count: number }
  | { kind: "item"; entity: Entity; depth: number };

/**
 * The article list, grouped the way World Anvil files them.
 *
 * Category paths nest, so every level of one is a heading that folds and takes
 * what sits under it — fifty-six lineage stubs collapse to a single row while
 * the nine characters above them stay visible. Grouping by folder is the other
 * view, since a folder says what kind of thing something is rather than where
 * a reader finds it.
 *
 * Out here rather than inside the component because it is the part with rules:
 * what counts towards a heading, what a fold hides, what order things come in.
 */
export function group(
  entities: Entity[],
  by: "category" | "folder",
  collapsed: Set<string>,
): Row[] {
  const sep = by === "category" ? " / " : "/";
  const keyOf = (e: Entity) =>
    by === "category" ? e.category || "Unfiled" : e.folder;

  const members = new Map<string, Entity[]>();
  for (const e of entities) {
    const key = keyOf(e);
    const list = members.get(key) ?? [];
    list.push(e);
    members.set(key, list);
  }

  // Every level of every path is a heading, including ones holding nothing of
  // their own: "Locations" heads "Locations / Nations" even with no article
  // filed directly under it.
  const paths = new Set<string>();
  for (const key of members.keys()) {
    const parts = key.split(sep);
    for (let i = 1; i <= parts.length; i++) paths.add(parts.slice(0, i).join(sep));
  }

  const out: Row[] = [];
  for (const path of [...paths].sort((a, b) => a.localeCompare(b))) {
    if ([...collapsed].some((c) => path.startsWith(c + sep))) continue;
    const parts = path.split(sep);
    const count = entities.filter((e) => {
      const key = keyOf(e);
      return key === path || key.startsWith(path + sep);
    }).length;
    out.push({
      kind: "head",
      key: path,
      label: parts[parts.length - 1],
      depth: parts.length - 1,
      count,
    });
    if (collapsed.has(path)) continue;
    // By title inside a group: the order the files happen to sit in says
    // nothing once the grouping is the category rather than the folder.
    const list = [...(members.get(path) ?? [])].sort((a, b) =>
      a.title.localeCompare(b.title),
    );
    for (const e of list) {
      out.push({ kind: "item", entity: e, depth: parts.length - 1 });
    }
  }
  return out;
}

/**
 * The class to draw an icon with, which is not always the class to send.
 *
 * World Anvil stores what its picker wrote, and some of those carry no style —
 * `fa-building-columns` rather than `fa-solid fa-building-columns`. Pro renders
 * that; the free set vendored here needs the style, so one is assumed for the
 * preview only. What gets pushed is whatever the file says.
 */
export function previewClass(value: string): string {
  const cls = value.trim();
  if (!cls || cls.startsWith("ra ")) return cls;
  return /fa-(solid|regular|light|thin|brands|duotone|sharp)/.test(cls)
    ? cls
    : `fa-solid ${cls}`;
}

/**
 * The class to draw an icon with at the size of a line of text. World Anvil
 * lets an icon carry its own size (`ra-3x`, `fa-2x`), which in a list row
 * would stand three times the height of the title beside it.
 */
export function rowIconClass(value: string): string {
  return previewClass(value)
    .split(/\s+/)
    .filter((c) => !/^(fa|ra)-(\d+x|lg|sm|xs|2xs|xl|2xl)$/.test(c))
    .join(" ");
}

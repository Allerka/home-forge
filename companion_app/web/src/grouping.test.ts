import { describe, expect, test } from "vitest";
import type { Entity } from "./api";
import { group, previewClass, rowIconClass } from "./grouping";

/** An entity with only the parts the list cares about filled in. */
function article(title: string, category: string, folder = "meridia/persons"): Entity {
  return {
    slug: title.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
    path: `${folder}/${title}/canon.md`,
    title,
    template: "person",
    status: "canon",
    wa_id: "id-" + title,
    wa_state: "public",
    icon: "",
    folder,
    category,
    words: 10,
    dirty: false,
    uncommitted: false,
  };
}

const corpus = [
  article("Aldwin VIII", "People / Notable Persons / Norland (People)"),
  article("Adrian I", "People / Notable Persons / Norland (People)"),
  article("Ali Belcourt", "People / Notable Persons"),
  article("Konrad", "People"),
  article("Norland", "Locations / Nations", "meridia/nations"),
  article("Stray", "", "meridia/_working"),
];

describe("grouping the article list", () => {
  test("every level of a path is a heading, including ones holding nothing", () => {
    const rows = group(corpus, "category", new Set());
    const heads = rows.filter((r) => r.kind === "head").map((r) => r.key);
    expect(heads).toContain("Locations");
    expect(heads).toContain("Locations / Nations");
    expect(heads).toContain("People / Notable Persons / Norland (People)");
  });

  test("a heading counts everything beneath it, not just its own", () => {
    const rows = group(corpus, "category", new Set());
    const people = rows.find((r) => r.kind === "head" && r.key === "People");
    expect(people).toMatchObject({ count: 4 });
  });

  test("an article with no category is filed under Unfiled", () => {
    const rows = group(corpus, "category", new Set());
    expect(rows.some((r) => r.kind === "head" && r.key === "Unfiled")).toBe(true);
  });

  test("folding a heading hides its articles but keeps the heading", () => {
    const folded = new Set(["People / Notable Persons / Norland (People)"]);
    const rows = group(corpus, "category", folded);
    expect(rows.some((r) => r.kind === "head" &&
      r.key === "People / Notable Persons / Norland (People)")).toBe(true);
    expect(rows.some((r) => r.kind === "item" && r.entity.title === "Aldwin VIII"))
      .toBe(false);
  });

  test("folding a parent takes its children's headings with it", () => {
    const rows = group(corpus, "category", new Set(["People"]));
    const heads = rows.filter((r) => r.kind === "head").map((r) => r.key);
    expect(heads).toContain("People");
    expect(heads).not.toContain("People / Notable Persons");
    expect(heads).not.toContain("People / Notable Persons / Norland (People)");
  });

  test("a fold does not catch a name that merely starts the same", () => {
    const rows = group(
      [article("A", "People"), article("B", "Peoples Republic")],
      "category",
      new Set(["People"]),
    );
    expect(rows.some((r) => r.kind === "item" && r.entity.title === "B")).toBe(true);
  });

  test("articles inside a group come in title order, not file order", () => {
    const rows = group(corpus, "category", new Set());
    const inNorland = rows
      .filter((r) => r.kind === "item" &&
        r.entity.category === "People / Notable Persons / Norland (People)")
      .map((r) => (r.kind === "item" ? r.entity.title : ""));
    expect(inNorland).toEqual(["Adrian I", "Aldwin VIII"]);
  });

  test("grouping by folder nests the same way", () => {
    const rows = group(corpus, "folder", new Set());
    const heads = rows.filter((r) => r.kind === "head").map((r) => r.key);
    expect(heads).toContain("meridia");
    expect(heads).toContain("meridia/persons");
  });

  test("an empty corpus makes no rows rather than throwing", () => {
    expect(group([], "category", new Set())).toEqual([]);
  });
});

describe("the icon preview class", () => {
  test("a bare Font Awesome name is given a style to draw with", () => {
    expect(previewClass("fa-building-columns")).toBe("fa-solid fa-building-columns");
  });

  test("a class that already names its style is left alone", () => {
    expect(previewClass("fa-brands fa-amazon-pay")).toBe("fa-brands fa-amazon-pay");
    expect(previewClass("fa-duotone fa-castle")).toBe("fa-duotone fa-castle");
  });

  test("RPG Awesome is left alone, having its own prefix", () => {
    expect(previewClass("ra ra-crown")).toBe("ra ra-crown");
  });

  test("in a list row, a size World Anvil's icon carries is dropped", () => {
    expect(rowIconClass("ra ra-3x ra-explosion")).toBe("ra ra-explosion");
    expect(rowIconClass("fa-sharp fa-solid fa-globe-stand fa-2x"))
      .toBe("fa-sharp fa-solid fa-globe-stand");
    expect(rowIconClass("fa-flag")).toBe("fa-solid fa-flag");
  });

  test("nothing stays nothing", () => {
    expect(previewClass("")).toBe("");
    expect(previewClass("   ")).toBe("");
  });
});

import { describe, expect, test } from "vitest";
import { href, parse } from "./route";

/**
 * Each screen has its own address, so a reload comes back to what was open.
 * The pair has to round-trip: an address parsed and written again is the same
 * address, or the back button lands somewhere else.
 */
describe("the address bar", () => {
  test("an article", () => {
    expect(parse("/e/norland")).toEqual({ kind: "entity", slug: "norland" });
  });

  test("the pages that are not articles", () => {
    expect(parse("/todo")).toEqual({ kind: "todo" });
    expect(parse("/chronology")).toEqual({ kind: "chronology" });
    expect(parse("/publish")).toEqual({ kind: "publish" });
    expect(parse("/images")).toEqual({ kind: "images" });
    expect(parse("/world")).toEqual({ kind: "world" });
  });

  test("the root, and anything nobody recognises", () => {
    expect(parse("/")).toEqual({ kind: "home" });
    expect(parse("/nowhere")).toEqual({ kind: "home" });
    expect(parse("")).toEqual({ kind: "home" });
  });

  test("an article route with no slug is not an article", () => {
    expect(parse("/e")).toEqual({ kind: "home" });
    expect(parse("/e/")).toEqual({ kind: "home" });
  });

  test("a slug survives the trip whatever is in it", () => {
    // An apostrophe needs no escaping and a slash very much does; both have to
    // come back as they went in, which is the part that matters.
    for (const slug of ["shen-dao", "a b", "a/b", "a%b", "westeran"]) {
      expect(parse(href({ kind: "entity", slug }))).toEqual({
        kind: "entity",
        slug,
      });
    }
  });

  test("every route writes an address that parses back to itself", () => {
    for (const route of [
      { kind: "home" } as const,
      { kind: "todo" } as const,
      { kind: "chronology" } as const,
      { kind: "publish" } as const,
      { kind: "images" } as const,
      { kind: "world" } as const,
      { kind: "entity", slug: "high-paladin-allerka" } as const,
    ]) {
      expect(parse(href(route))).toEqual(route);
    }
  });
});

import { beforeEach, describe, expect, test } from "vitest";
import { sameShape, stored } from "./prefs";

/**
 * A view setting that survives a reload, and what happens when what survived
 * is not what the setting expects.
 *
 * `typeof null` is "object", so a stored null passed for an array and reached
 * code that called .filter on it — a white screen from a preference.
 */
describe("reading a stored setting", () => {
  beforeEach(() => window.localStorage.clear());

  test("null never passes for an array", () => {
    expect(sameShape(null, [])).toBe(false);
    expect(sameShape(null, {})).toBe(false);
    expect(sameShape(null, "")).toBe(false);
  });

  test("an array passes only for an array", () => {
    expect(sameShape([], [])).toBe(true);
    expect(sameShape([1, 2], [])).toBe(true);
    expect(sameShape({}, [])).toBe(false);
    expect(sameShape("x", [])).toBe(false);
  });

  test("the plain kinds pass for their own", () => {
    expect(sameShape("x", "")).toBe(true);
    expect(sameShape(true, false)).toBe(true);
    expect(sameShape(3, 0)).toBe(true);
    expect(sameShape("3", 0)).toBe(false);
  });

  test("a setting nobody has written falls back", () => {
    expect(stored("collapsedGroups", ["a"])).toEqual(["a"]);
  });

  test("a stored null falls back rather than reaching the caller", () => {
    window.localStorage.setItem("meridia.collapsedGroups", "null");
    expect(stored<string[]>("collapsedGroups", [])).toEqual([]);
  });

  test("a value of the wrong shape falls back", () => {
    window.localStorage.setItem("meridia.groupBy", '["not a string"]');
    expect(stored("groupBy", "category")).toBe("category");
  });

  test("text that is not JSON at all falls back", () => {
    window.localStorage.setItem("meridia.showStubs", "{oh dear");
    expect(stored("showStubs", false)).toBe(false);
  });

  test("a value of the right shape comes back", () => {
    window.localStorage.setItem("meridia.collapsedGroups", '["People"]');
    expect(stored<string[]>("collapsedGroups", [])).toEqual(["People"]);
  });
});

describe("a stored value of the wrong shape", () => {
  test("an array does not stand in for a settings object", () => {
    // `typeof []` is "object", so without a check for it a stored array
    // passed for an object and every field of it read as undefined.
    expect(sameShape(["a", "b"], { at: "", plan: null })).toBe(false);
    expect(sameShape({ at: "", plan: null }, { at: "", plan: null })).toBe(true);
  });

  test("and an object does not stand in for a list", () => {
    expect(sameShape({ 0: "a" }, [])).toBe(false);
  });
});

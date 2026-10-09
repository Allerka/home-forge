import { expect, test } from "vitest";
import { offered } from "./pinArticles";

const ARTICLES = [
  { id: "l1", title: "Eastland", class: "Location" },
  { id: "s1", title: "Westfall", class: "Settlement" },
  { id: "k1", title: "Lifestream Dam", class: "Landmark" },
  { id: "o1", title: "Norland", class: "Organization" },
  { id: "e1", title: "Norlish", class: "Ethnicity" },
];

test("a pin is offered places", () => {
  expect(offered(ARTICLES, false).map((a) => a.id)).toEqual(["l1", "s1", "k1"]);
});

test("every article when asked", () => {
  expect(offered(ARTICLES, true)).toHaveLength(ARTICLES.length);
});

test("the article a pin already opens is kept, whatever it is", () => {
  expect(offered(ARTICLES, false, "o1").map((a) => a.id)).toEqual(["l1", "s1", "k1", "o1"]);
});

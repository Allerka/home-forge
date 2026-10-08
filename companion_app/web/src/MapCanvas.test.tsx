import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MapCanvas from "./MapCanvas";
import { changes, draftOf } from "./pinDraft";
import type { MapPlace, WorldMap } from "./api";

/**
 * The map's pin panel. Leaflet draws nothing in jsdom, so what is checked here
 * is what the panel starts from and what a save sends; the map itself was
 * checked against the live World Map in the browser.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PLACE: MapPlace = {
  id: "k1", title: "Norland City", x: 3684, y: 3808, picture: "",
  type: "t1", description: "The capital.", state: "public",
  link: { field: "targetLocation", id: "c1", title: "Norland City" },
};

test("an open pin starts from what World Anvil holds", () => {
  expect(draftOf(PLACE)).toEqual({
    id: "k1", title: "Norland City", description: "The capital.", x: 3684, y: 3808,
    type: "t1", article: "c1", private: false,
  });
  // A pin that opens another map links to no article.
  expect(draftOf({ ...PLACE, link: { field: "targetMap", id: "m2", title: "Westfall Region" } })
    .article).toBe("");
});

test("saving sends only what was changed", () => {
  const was = draftOf(PLACE);
  expect(changes(was, was)).toEqual({});
  expect(changes(was, { ...was, title: "Norland" })).toEqual({ title: "Norland" });
  // A move sends both coordinates, whichever of them changed.
  expect(changes(was, { ...was, x: 3700 })).toEqual({ x: 3700, y: 3808 });
  expect(changes(was, { ...was, article: "", private: true }))
    .toEqual({ article: "", private: true });
});

test("a pin is only made after Add a pin is pressed", async () => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ types: [] })));
  const map: WorldMap = { id: "m1", title: "World Map", pins: 1,
                          image: "https://example.invalid/map.png", places: [PLACE] };
  render(<MapCanvas map={map} articles={[]} onChanged={() => {}} />);
  const add = screen.getByRole("button", { name: "Add a pin" });
  await userEvent.click(add);
  expect(screen.getByRole("button", { name: /Click the map to place it/ })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: /Click the map to place it/ }));
  expect(screen.getByRole("button", { name: "Add a pin" })).toBeTruthy();
});

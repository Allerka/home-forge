import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MapsPage from "./MapsPage";
import type { MapPin } from "./api";

/**
 * The pins on the world's maps, listed under each map with a title and an
 * article that can both be changed. An unlinked pin starts out offered the
 * article its title names. Nothing is written until Save.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  // The Every article switch is remembered, so one test's choice is cleared.
  window.localStorage.clear();
});

const ARTICLES = [
  { id: "s1", title: "Westfall", class: "Settlement" },
  { id: "o1", title: "Norland", class: "Organization" },
  { id: "c1", title: "Norland City", class: "Settlement" },
];

function pin(over: Partial<MapPin>): MapPin {
  return { map: "World Map", mapId: "m1", id: "k1", title: "Westfall",
           linked: null, article: ARTICLES[0], problem: "", ...over };
}

function backend(pins: MapPin[]) {
  const sent: { url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      sent.push({ url, body: JSON.parse(String(init.body)) });
      return new Response(JSON.stringify({ id: "x", changed: ["title"], failed: [], link: null }));
    }
    if (url.startsWith("/api/maps/types")) {
      return new Response(JSON.stringify({ types: [] }));
    }
    return new Response(JSON.stringify({
      pins, maps: [{ id: "m1", title: "World Map", pins: pins.length, image: "", places: [] }],
      articles: ARTICLES,
    }));
  });
  return sent;
}

const LINKED = pin({ id: "k3", title: "Norland City", article: null,
                     linked: { field: "targetLocation", id: "c1", title: "Norland City" } });

test("every pin's title and article can be changed in the list", async () => {
  backend([
    pin({}),
    pin({ id: "k2", title: "", article: null, problem: "the pin has no title to go by" }),
    LINKED,
  ]);
  render(<MapsPage onClose={() => {}} />);
  // An unlinked pin starts with the article its title names.
  const proposed = await screen.findByLabelText("article for Westfall");
  expect((proposed as HTMLSelectElement).value).toBe("s1");
  expect(screen.getByText("proposed from the pin's title")).toBeTruthy();
  // A linked pin can be changed too, and shows what it opens.
  expect((screen.getByLabelText("article for Norland City") as HTMLSelectElement).value)
    .toBe("c1");
  expect((screen.getByLabelText("title of Norland City") as HTMLInputElement).value)
    .toBe("Norland City");
  expect(screen.getByText("the pin has no title to go by")).toBeTruthy();
  // The proposal is a change waiting to be saved; nothing else is yet.
  expect(screen.getByRole("button", { name: "Save 1 pin" })).toBeTruthy();
});

test("saving sends each changed pin only what changed in it", async () => {
  const sent = backend([pin({}), LINKED]);
  render(<MapsPage onClose={() => {}} />);
  const title = await screen.findByLabelText("title of Norland City");
  // Norland is an Organization, so the list has to be widened to offer it.
  await userEvent.click(screen.getByLabelText("Every article"));
  await userEvent.clear(title);
  await userEvent.type(title, "Norland");
  await userEvent.selectOptions(screen.getByLabelText("article for Norland City"), "o1");
  await userEvent.click(screen.getByRole("button", { name: "Save 2 pins" }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent).toEqual([
    { url: "/api/maps/pins/k1", body: { article: "s1" } },
    { url: "/api/maps/pins/k3", body: { title: "Norland", article: "o1" } },
  ]);
  expect(await screen.findByText(/Saved 2 pins, each read back/)).toBeTruthy();
});

test("taking a link off sends it as nothing", async () => {
  const sent = backend([LINKED]);
  render(<MapsPage onClose={() => {}} />);
  await userEvent.selectOptions(await screen.findByLabelText("article for Norland City"), "");
  await userEvent.click(screen.getByRole("button", { name: "Save 1 pin" }));
  await waitFor(() => expect(sent).toEqual([
    { url: "/api/maps/pins/k3", body: { article: "" } }]));
});

test("a pin is offered places unless every article is asked for", async () => {
  backend([pin({}), LINKED]);
  render(<MapsPage onClose={() => {}} />);
  const choice = await screen.findByLabelText("article for Norland City");
  const names = () => [...choice.querySelectorAll("option")].map((o) => o.textContent);
  // Westfall and Norland City are settlements; Norland, an Organization, is not offered.
  expect(names()).toEqual(["(nothing)", "Westfall · Settlement", "Norland City · Settlement"]);
  await userEvent.click(screen.getByLabelText("Every article"));
  expect(names()).toContain("Norland · Organization");
  // And the choice is remembered for next time.
  expect(window.localStorage.getItem("meridia.mapPinsEveryArticle")).toBe("true");
});

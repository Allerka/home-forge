import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MapsPage from "./MapsPage";
import type { MapPin } from "./api";

/**
 * The pins on the world's maps. An unlinked pin is offered the article its
 * title names, from a list of every article, and nothing is written until
 * Link is pressed.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ARTICLES = [
  { id: "s1", title: "Westfall", class: "Settlement" },
  { id: "o1", title: "Norland", class: "Organization" },
];

function pin(over: Partial<MapPin>): MapPin {
  return { map: "World Map", mapId: "m1", id: "k1", title: "Westfall",
           linked: null, article: ARTICLES[0], problem: "", ...over };
}

function backend(pins: MapPin[]) {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      sent.push(body);
      return new Response(JSON.stringify({
        linked: body.links.map((l: { id: string }) => ({ id: l.id, title: "Westfall",
                                                          field: "targetLocation" })),
        failed: [],
      }));
    }
    return new Response(JSON.stringify({
      pins, maps: [{ id: "m1", title: "World Map", pins: pins.length }],
      articles: ARTICLES,
    }));
  });
  return sent;
}

test("each unlinked pin is offered the article its title names", async () => {
  backend([
    pin({}),
    pin({ id: "k2", title: "", article: null, problem: "the pin has no title to go by" }),
    pin({ id: "k3", title: "Norland City", article: null,
          linked: { field: "targetLocation", id: "c1", title: "Norland City" } }),
  ]);
  render(<MapsPage onClose={() => {}} />);
  const choice = await screen.findByLabelText("article for Westfall");
  expect((choice as HTMLSelectElement).value).toBe("s1");
  // Every article is offered, plus leaving it unlinked.
  expect(choice.querySelectorAll("option")).toHaveLength(ARTICLES.length + 1);
  expect((screen.getByLabelText("article for an untitled pin") as HTMLSelectElement).value)
    .toBe("");
  expect(screen.getByText("the pin has no title to go by")).toBeTruthy();
  // A linked pin says what it opens and offers nothing to change.
  expect(screen.queryByLabelText("article for Norland City")).toBeNull();
  expect(screen.getByRole("button", { name: "Link 1 pin" })).toBeTruthy();
});

test("linking sends only the pins given an article, and says how it went", async () => {
  const sent = backend([
    pin({}),
    pin({ id: "k2", title: "", article: null, problem: "the pin has no title to go by" }),
  ]);
  render(<MapsPage onClose={() => {}} />);
  const untitled = await screen.findByLabelText("article for an untitled pin");
  await userEvent.selectOptions(untitled, "o1");
  const header = screen.getByRole("button", { name: "Link 2 pins" });
  await userEvent.click(header);
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toEqual({ links: [{ id: "k1", article: "s1" }, { id: "k2", article: "o1" }] });
  expect(await screen.findByText(/Linked 2 pins, each read back/)).toBeTruthy();
  expect(within(document.body).getByText("World Map")).toBeTruthy();
});

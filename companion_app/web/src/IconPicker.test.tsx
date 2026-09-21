import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import IconPicker from "./IconPicker";

/**
 * Choosing the article's icon.
 *
 * Two things went wrong here and both are covered. An icon the corpus already
 * wore could not be found in the list, because the generator kept one name per
 * glyph and dropped the aliases — so building-columns was missing while bank
 * was there. And an icon sent to World Anvil left the cached article behind,
 * so the next check called the site's copy newer than the file.
 *
 * The list is fetched once and kept for the session, so every test in this file
 * sees the same icons whatever the fetch of the moment says.
 */

const icons = [
  { cls: "fa-solid fa-bank", name: "bank", set: "solid", glyph: "" },
  { cls: "fa-solid fa-building-columns", name: "building-columns", set: "solid", glyph: "" },
  { cls: "fa-solid fa-university", name: "university", set: "solid", glyph: "" },
  { cls: "fa-solid fa-crown", name: "crown", set: "solid", glyph: "" },
  { cls: "ra ra-castle-flag", name: "castle-flag", set: "rpg", glyph: "" },
];

function serving(pushed: Record<string, unknown> = {}) {
  const sent: string[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method) sent.push(`${init.method} ${url}`);
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url === "/icons/icons.json") return answer(icons);
    return answer({
      slug: "norland", tracked: true, local: "fa-solid fa-crown",
      live: "fa-solid fa-crown", differs: false, moved: true, verified: true,
      ...pushed,
    });
  });
  return { fetcher, sent };
}

type Live = Parameters<typeof IconPicker>[0]["live"];

function mounted(value: string, live: Live = null, pushed = {}) {
  const served = serving(pushed);
  vi.stubGlobal("fetch", served.fetcher);
  const onChange = vi.fn();
  const onPushed = vi.fn();
  render(
    <IconPicker
      slug="norland"
      value={value}
      live={live}
      onChange={onChange}
      onPushed={onPushed}
    />,
  );
  return { ...served, onChange, onPushed };
}

/** Open the grid and wait for the icons to arrive in it. */
async function browsing(value = "") {
  const state = mounted(value);
  await userEvent.click(screen.getByRole("button", { name: /none|fa-/ }));
  await waitFor(() => expect(screen.getByPlaceholderText(/Search 5 icons/)).toBeDefined());
  return state;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("finding an icon", () => {
  test("every name is searchable, aliases included", async () => {
    await browsing();
    await userEvent.type(screen.getByPlaceholderText(/Search/), "building-columns");
    expect(screen.getByText("building-columns")).toBeDefined();
    expect(screen.queryByText("crown")).toBeNull();
  });

  test("a name matches on any part of it", async () => {
    await browsing();
    await userEvent.type(screen.getByPlaceholderText(/Search/), "castle");
    expect(screen.getByText("castle-flag")).toBeDefined();
  });

  test("a search matching nothing says so", async () => {
    await browsing();
    await userEvent.type(screen.getByPlaceholderText(/Search/), "zzzz");
    expect(screen.getByText("Nothing matches that.")).toBeDefined();
  });

  test("names sharing one picture say which others they are", async () => {
    await browsing();
    const title = screen.getByTitle(/fa-solid fa-building-columns/).title;
    expect(title).toMatch(/also:/);
    expect(title).toMatch(/bank/);
    expect(title).toMatch(/university/);
    // Not listed as an alias of itself.
    expect(title.split("also:")[1]).not.toMatch(/building-columns/);
  });

  test("an icon with a picture of its own says nothing about aliases", async () => {
    await browsing();
    expect(screen.getByTitle(/fa-solid fa-crown/).title).not.toMatch(/also:/);
  });

  test("the one in use is marked as chosen", async () => {
    await browsing("fa-solid fa-crown");
    expect(screen.getByTitle(/fa-solid fa-crown/).className).toMatch(/bg-slate-800/);
    expect(screen.getByTitle(/fa-solid fa-bank/).className).not.toMatch(/bg-slate-800/);
  });
});

describe("choosing one", () => {
  test("hands up the class and closes", async () => {
    const { onChange } = await browsing();
    await userEvent.click(screen.getByTitle(/fa-solid fa-crown/));
    expect(onChange).toHaveBeenCalledWith("fa-solid fa-crown");
    expect(screen.queryByPlaceholderText(/Search/)).toBeNull();
  });

  test("clearing hands up nothing at all", async () => {
    const { onChange } = await browsing("fa-solid fa-crown");
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(onChange).toHaveBeenCalledWith("");
  });

  test("choosing does not send anything on its own", async () => {
    const { sent } = await browsing();
    await userEvent.click(screen.getByTitle(/fa-solid fa-crown/));
    expect(sent).toEqual([]);
  });
});

describe("what World Anvil holds", () => {
  const differing = {
    slug: "norland", tracked: true, local: "fa-solid fa-crown",
    live: "", differs: true,
  };

  test("an icon the site does not have is offered for sending", async () => {
    mounted("fa-solid fa-crown", differing);
    expect(screen.getByText(/World Anvil has none/)).toBeDefined();
    expect(screen.getByRole("button", { name: "Send it" })).toBeDefined();
  });

  test("a different icon on the site is named", async () => {
    mounted("fa-solid fa-crown", { ...differing, live: "fa-solid fa-bank" });
    expect(screen.getByText(/World Anvil has fa-solid fa-bank/)).toBeDefined();
  });

  test("sending it asks the page to read the article again", async () => {
    const { sent, onPushed } = mounted("fa-solid fa-crown", differing);
    await userEvent.click(screen.getByRole("button", { name: "Send it" }));
    await waitFor(() => expect(onPushed).toHaveBeenCalled());
    expect(sent).toEqual(["POST /api/entities/norland/icon"]);
  });

  test("a matching icon says so and offers no button", async () => {
    mounted("fa-solid fa-crown", {
      slug: "norland", tracked: true, local: "fa-solid fa-crown",
      live: "fa-solid fa-crown", differs: false,
    });
    expect(screen.getByText(/on the article/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Send it" })).toBeNull();
  });

  test("an entity not on World Anvil is not asked about", async () => {
    mounted("fa-solid fa-crown", {
      slug: "gravelmaw", tracked: false, local: "fa-solid fa-crown",
      reason: "no wa_id; this entity is not on World Anvil yet",
    });
    expect(screen.queryByRole("button", { name: "Send it" })).toBeNull();
    expect(screen.queryByText(/World Anvil has/)).toBeNull();
  });
});

import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import LinkTyping, { forgetTargets, linked, matching } from "./LinkTyping";
import type { LinkTarget } from "./api";

/**
 * Typing a link by hand: `@[` opens a list of every article, what follows
 * narrows it, and choosing one writes the mention.
 */

const id = (n: number) => `00000000-0000-0000-0000-${String(n).padStart(12, "0")}`;
const LOWBRIDGE: LinkTarget = { title: "Lowbridge", kind: "location", target: `location:${id(1)}` };
const WESTERRA: LinkTarget = { title: "Westerra", kind: "organization", target: `organization:${id(2)}` };
const KUNSKA: LinkTarget = { title: "Harborough", kind: "location", target: `location:${id(3)}` };
const SOUTHMERE_CITY: LinkTarget = { ...KUNSKA, alias: "Southmere City" };
const TARGETS = [KUNSKA, WESTERRA, LOWBRIDGE, SOUTHMERE_CITY];

function serving() {
  const fetcher = vi.fn(() =>
    Promise.resolve(new Response(JSON.stringify({ targets: TARGETS }), { status: 200 })));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

function Box({ start = "" }: { start?: string }) {
  const [value, setValue] = useState(start);
  return (
    <>
      <LinkTyping aria-label="History" value={value} onChange={setValue} />
      <output aria-label="text">{value}</output>
    </>
  );
}

const text = () => screen.getByLabelText("text").textContent;

afterEach(() => {
  cleanup();
  forgetTargets();
  vi.unstubAllGlobals();
});

describe("which articles a query offers", () => {
  test("those it starts come before those that only hold it", () => {
    expect(matching(TARGETS, "sa").map((t) => t.alias || t.title))
      .toEqual(["Westerra", "Southmere City"]);
    expect(matching(TARGETS, "enn").map((t) => t.title)).toEqual(["Lowbridge"]);
  });

  test("a title's own The stays out of the link, and the name still finds it", () => {
    const WAR: LinkTarget = { title: "The Border War", kind: "militaryConflict",
                              target: `militaryConflict:${id(5)}` };
    expect(matching([LOWBRIDGE, WAR], "ecl")).toEqual([WAR]);
    expect(linked("the @[Ecl", 4, 9, WAR).value).toBe(`the @[Border War](militaryConflict:${id(5)})`);
  });

  test("the mention keeps the name chosen, and eats a bracket typed by hand", () => {
    expect(linked("in @[Saer] fell", 3, 9, SOUTHMERE_CITY)).toEqual({
      value: `in @[Southmere City](location:${id(3)}) fell`,
      caret: 3 + `@[Southmere City](location:${id(3)})`.length,
    });
  });
});

describe("typing a link", () => {
  test("@[ opens the list, typing narrows it, and Enter writes the link", async () => {
    const fetcher = serving();
    render(<Box />);
    await userEvent.type(screen.getByLabelText("History"), "The siege of @[[Var");
    expect(await screen.findByRole("option", { name: /Lowbridge/ })).toBeDefined();
    expect(screen.getAllByRole("option")).toHaveLength(1);
    await userEvent.keyboard("{Enter} ended.");
    expect(text()).toBe(`The siege of @[Lowbridge](location:${id(1)}) ended.`);
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  test("the arrows move through the list and a click chooses", async () => {
    serving();
    render(<Box />);
    const box = screen.getByLabelText("History");
    await userEvent.type(box, "@[[Sa");
    await screen.findByRole("option", { name: /Westerra/ });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(text()).toBe(`@[Southmere City](location:${id(3)})`);

    await userEvent.type(box, " and @[[");
    await userEvent.click(await screen.findByRole("option", { name: /^Westerra/ }));
    expect(text()).toBe(`@[Southmere City](location:${id(3)}) and @[Westerra](organization:${id(2)})`);
  });

  test("Escape closes it and leaves the text as typed", async () => {
    serving();
    render(<Box />);
    await userEvent.type(screen.getByLabelText("History"), "@[[Var");
    await screen.findByRole("listbox");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).toBeNull();
    await userEvent.keyboard("x");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(text()).toBe("@[Varx");
  });

  test("a name no article has says so", async () => {
    serving();
    render(<Box />);
    await userEvent.type(screen.getByLabelText("History"), "@[[Zzz");
    expect(await screen.findByText("No article is called that.")).toBeDefined();
  });
});

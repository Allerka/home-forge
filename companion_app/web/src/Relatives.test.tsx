import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Relatives from "./Relatives";
import type { Entity, Relative } from "./api";

/**
 * The parents an article carries, and setting them.
 *
 * Unlike everything else in this editor these are written straight to World
 * Anvil. There is no local value: parents are not in the canon file and never
 * have been, so there is nothing to save and nothing to push. The panel has to
 * say so, because a change here leaves the machine immediately.
 *
 * Clearing is the case to watch. It has to send null. The `{"id": null}` shape
 * every other link field takes is accepted by World Anvil with a 200 and
 * changes nothing, so a clear written the obvious way reports success and
 * leaves the parent where it was.
 */

function parent(over: Partial<Relative> = {}): Relative {
  return {
    key: "parentBiological1",
    label: "Parent",
    title: "Lucilia Norland",
    wa_id: "a227def3",
    slug: "lucilia-norland",
    ...over,
  };
}

function person(title: string, slug: string): Entity {
  return {
    slug, title, path: `meridia/persons/${slug}/canon.md`, template: "person",
    status: "canon", wa_id: "id-" + slug, wa_state: "public",
    folder: "meridia/persons", category: "People", words: 100,
    dirty: false, uncommitted: false,
  };
}

const PEOPLE = [
  person("Lucilia Norland", "lucilia-norland"),
  person("Aldwin I", "aldwin-i"),
  person("Melissa I", "melissa-i"),
];

function serving(answer: Record<string, unknown> = {}) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    sent.push({
      url,
      method: init?.method ?? "GET",
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    });
    return Promise.resolve(
      new Response(
        JSON.stringify({
          slug: "adrian-i", moved: true, verified: true, relatives: [], ...answer,
        }),
        { status: 200 },
      ),
    );
  });
  vi.stubGlobal("fetch", fetcher);
  return sent;
}

function mounted(relatives: Relative[], answer: Record<string, unknown> = {}) {
  const sent = serving(answer);
  const onOpen = vi.fn();
  const onChanged = vi.fn();
  render(
    <Relatives
      slug="adrian-i"
      relatives={relatives}
      people={PEOPLE}
      onOpen={onOpen}
      onChanged={onChanged}
    />,
  );
  return { sent, onOpen, onChanged };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what it shows", () => {
  test("a slot for each parent the article has", () => {
    mounted([
      parent(),
      parent({ key: "parentBiological2", title: "Aldwin I", slug: "aldwin-i" }),
    ]);
    const slots = screen.getAllByRole("combobox");
    expect(slots).toHaveLength(2);
    expect(slots[0]).toHaveProperty("value", "lucilia-norland");
    expect(slots[1]).toHaveProperty("value", "aldwin-i");
  });

  test("says the change does not go in this file", () => {
    mounted([parent()]);
    expect(screen.getByText(/written straight to World Anvil/)).toBeDefined();
    expect(screen.getByText(/not held in this file/)).toBeDefined();
  });

  test("an article with no parents offers to add one", () => {
    mounted([]);
    expect(screen.getByRole("button", { name: "add a parent" })).toBeDefined();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  test("and says where they live before anything is pressed", () => {
    mounted([]);
    expect(screen.getByText(/held on World Anvil, not in this file/)).toBeDefined();
  });

  test("the adoptive and surrogate slots stay out of the way until asked for", async () => {
    mounted([parent()]);
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "more" }));
    expect(screen.getAllByRole("combobox")).toHaveLength(5);
    expect(screen.getByLabelText("Surrogate parent")).toBeDefined();
  });

  test("only people are offered as parents", () => {
    mounted([parent()]);
    const offered = Array.from(
      screen.getByRole("combobox").querySelectorAll("option"),
    ).map((o) => o.textContent);
    expect(offered).toContain("Melissa I");
    expect(offered).toContain("(no parent)");
  });

  test("a parent the corpus does not carry is still named", () => {
    mounted([parent({ title: "Someone Else", slug: null })]);
    expect(screen.getByText(/Someone Else \(not an entity here\)/)).toBeDefined();
  });

  test("a parent that is an entity here can be opened", async () => {
    const { onOpen } = mounted([parent()]);
    await userEvent.click(screen.getByRole("button", { name: "open" }));
    expect(onOpen).toHaveBeenCalledWith("lucilia-norland");
  });
});

describe("setting one", () => {
  test("sends the slug for that slot, and nothing else", async () => {
    const { sent } = mounted([parent()]);
    await userEvent.selectOptions(screen.getByRole("combobox"), "aldwin-i");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PUT");
    expect(sent[0].url).toBe("/api/entities/adrian-i/parents");
    expect(sent[0].body).toEqual({ parents: { parentBiological1: "aldwin-i" } });
  });

  test("clearing sends null rather than an empty id", async () => {
    const { sent } = mounted([parent()]);
    await userEvent.selectOptions(screen.getByRole("combobox"), "");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ parents: { parentBiological1: null } });
  });

  test("hands back what the article carries afterwards", async () => {
    const after = [parent({ title: "Aldwin I", slug: "aldwin-i" })];
    const { onChanged } = mounted([parent()], { relatives: after });
    await userEvent.selectOptions(screen.getByRole("combobox"), "aldwin-i");
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(after));
  });

  test("a write the site took but did not keep is reported", async () => {
    mounted([parent()], { verified: false, failed: ["parentBiological1"] });
    await userEvent.selectOptions(screen.getByRole("combobox"), "aldwin-i");
    await waitFor(() =>
      expect(screen.getByText(/took the change but did not keep it/)).toBeDefined(),
    );
  });

  test("a refusal is shown in words", async () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(
        new Response(JSON.stringify({ detail: "an article cannot be its own parent" }),
          { status: 409 }),
      ),
    );
    render(
      <Relatives
        slug="adrian-i"
        relatives={[parent()]}
        people={PEOPLE}
        onOpen={() => {}}
        onChanged={() => {}}
      />,
    );
    await userEvent.selectOptions(screen.getByRole("combobox"), "aldwin-i");
    await waitFor(() =>
      expect(screen.getByText("an article cannot be its own parent")).toBeDefined(),
    );
  });

  test("adding a first parent writes to the biological slot", async () => {
    const { sent } = mounted([]);
    await userEvent.click(screen.getByRole("button", { name: "add a parent" }));
    await userEvent.selectOptions(
      screen.getByLabelText("First parent"),
      "melissa-i",
    );
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ parents: { parentBiological1: "melissa-i" } });
  });
});

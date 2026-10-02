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
    status: "canon", wa_id: "id-" + slug, wa_state: "public", icon: "",
    folder: "meridia/persons", category: "People", words: 100,
    dirty: false, uncommitted: false,
  };
}

const PEOPLE = [
  person("Lucilia Norland", "lucilia-norland"),
  person("Aldwin I", "aldwin-i"),
  person("Melissa I", "melissa-i"),
];

function serving(answer: Record<string, unknown> = {},
                 kin: Record<string, unknown> | null = null) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    // The panel reads the cached lineage on mount, for children and
    // co-parents. Only the writes are recorded here.
    if (url.startsWith("/api/lineage") && method === "GET") {
      return Promise.resolve(new Response(JSON.stringify(
        kin ?? { read: "2026-09-21 21:42:55", children: [], coParents: [],
               spouses: [] },
      ), { status: 200 }));
    }
    sent.push({
      url,
      method,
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

function mounted(relatives: Relative[], answer: Record<string, unknown> = {},
                 kin: Record<string, unknown> | null = null) {
  const sent = serving(answer, kin);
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
    expect(screen.getByRole("button", { name: "add a parent or a spouse" }))
      .toBeDefined();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  test("and says where they live before anything is pressed", () => {
    mounted([]);
    expect(screen.getByText(/parents live on World Anvil, spouses in this file/))
      .toBeDefined();
  });

  test("the adoptive and surrogate slots stay out of the way until asked for", async () => {
    mounted([parent()]);
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "more" }));
    // Five parent slots, and the one that adds a spouse.
    expect(screen.getAllByRole("combobox")).toHaveLength(6);
    expect(screen.getByLabelText("Surrogate parent")).toBeDefined();
    expect(screen.getByLabelText("Add a spouse")).toBeDefined();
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
    await userEvent.click(
      screen.getByRole("button", { name: "add a parent or a spouse" }));
    await userEvent.selectOptions(
      screen.getByLabelText("First parent"),
      "melissa-i",
    );
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ parents: { parentBiological1: "melissa-i" } });
  });
});

describe("children and partners, which the API never sends", () => {
  const kin = {
    read: "2026-09-21 21:42:55",
    children: [
      { slug: "adrian-ii", title: "Adrian II" },
      { slug: "ariel-i", title: "Ariel I" },
    ],
    coParents: [
      { slug: "melissa-i", title: "Melissa I", children: ["adrian-ii", "ariel-i"] },
    ],
  };

  test("children are listed and open", async () => {
    const { onOpen } = mounted([parent()], {}, kin);
    await waitFor(() => expect(screen.getByText("Children")).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "Adrian II" }));
    expect(onOpen).toHaveBeenCalledWith("adrian-ii");
  });

  test("one child is not called children", async () => {
    mounted([parent()], {}, { ...kin, children: [kin.children[0]] });
    await waitFor(() => expect(screen.getByText("Child")).toBeDefined());
    expect(screen.queryByText("Children")).toBeNull();
  });

  test("the other parent is named, with how many they share", async () => {
    mounted([parent()], {}, kin);
    await waitFor(() => expect(screen.getByText("With")).toBeDefined());
    expect(screen.getByRole("button", { name: "Melissa I" })).toBeDefined();
    expect(screen.getByText(/2 children/)).toBeDefined();
  });

  test("two partners are two lines, each with its own children", async () => {
    // The corpus has one of these: two husbands, three children between them.
    mounted([parent()], {}, {
      read: "2026-09-21",
      children: [
        { slug: "corwin", title: "Corwin" },
        { slug: "elise-iii", title: "Elise III" },
        { slug: "pirra", title: "Pirra" },
      ],
      coParents: [
        { slug: "karl-i", title: "Karl I", children: ["corwin", "pirra"] },
        { slug: "haverly", title: "Haverly", children: ["elise-iii"] },
      ],
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Karl I" })).toBeDefined(),
    );
    expect(screen.getByRole("button", { name: "Haverly" })).toBeDefined();
    expect(screen.getByText(/2 children/)).toBeDefined();
    expect(screen.getByText(/1 child$/)).toBeDefined();
    // All three are listed once, under the one Children heading.
    expect(screen.getByText("Children")).toBeDefined();
    for (const name of ["Corwin", "Elise III", "Pirra"]) {
      expect(screen.getByRole("button", { name })).toBeDefined();
    }
  });

  test("says where the figures came from", async () => {
    mounted([parent()], {}, kin);
    await waitFor(() =>
      expect(screen.getByText(/worked out from the lineage/)).toBeDefined(),
    );
  });

  test("a reading never taken offers to take one", async () => {
    mounted([parent()], {}, { read: null, children: [], coParents: [] });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read the lineage" })).toBeDefined(),
    );
    expect(screen.getByText(/reading every person once/)).toBeDefined();
  });

  test("and taking one asks the backend for it", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      asked.push(`${init?.method ?? "GET"} ${url}`);
      return Promise.resolve(new Response(JSON.stringify(
        { read: null, children: [], coParents: [], counts: {}, failed: [] },
      ), { status: 200 }));
    });
    render(
      <Relatives slug="adrian-i" relatives={[parent()]} people={PEOPLE}
        onOpen={() => {}} onChanged={() => {}} />,
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read the lineage" })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: "read the lineage" }));
    await waitFor(() => expect(asked).toContain("POST /api/lineage/pull"));
  });

  test("a cache holding nothing for this person says nothing", async () => {
    mounted([parent()], {}, { read: "2026-09-21", children: [], coParents: [] });
    await waitFor(() => expect(screen.getByRole("combobox")).toBeDefined());
    expect(screen.queryByText(/worked out from the lineage/)).toBeNull();
    expect(screen.queryByText("Children")).toBeNull();
  });

  test("a cache missing its lists does not stop the panel drawing", async () => {
    mounted([parent()], {}, { read: "2026-09-21" } as Record<string, unknown>);
    await waitFor(() => expect(screen.getByRole("combobox")).toBeDefined());
  });

  test("setting a parent reads the derived half again", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      seen.push(`${init?.method ?? "GET"} ${url}`);
      return Promise.resolve(new Response(JSON.stringify({
        slug: "adrian-i", moved: true, verified: true, relatives: [],
        read: "2026-09-21", children: [], coParents: [],
      }), { status: 200 }));
    });
    render(
      <Relatives slug="adrian-i" relatives={[parent()]} people={PEOPLE}
        onOpen={() => {}} onChanged={() => {}} />,
    );
    await userEvent.selectOptions(screen.getByRole("combobox"), "aldwin-i");
    await waitFor(() =>
      expect(seen.filter((s) => s.startsWith("GET /api/lineage")).length)
        .toBeGreaterThan(1),
    );
  });
});

describe("a marriage", () => {
  /**
   * The one relationship on this panel that goes into the file rather than to
   * the site. World Anvil's editor sets spouses and its API returns none at
   * any granularity, so a pull cannot bring one back and a push has nowhere to
   * put one. The corpus is the only place it can live.
   */
  const wed = (...slugs: string[]) => ({
    read: "2026-09-21 21:42:55", children: [], coParents: [],
    spouses: slugs.map((s) => ({
      slug: s, title: PEOPLE.find((p) => p.slug === s)!.title,
    })),
  });

  test("shows who somebody is married to", async () => {
    mounted([], {}, wed("melissa-i"));
    await waitFor(() => expect(screen.getByText("Spouse")).toBeDefined());
    expect(screen.getByLabelText("Married to Melissa I")).toBeDefined();
  });

  test("and says it is the file holding it, not the site", async () => {
    mounted([], {}, wed("melissa-i"));
    await waitFor(() =>
      expect(screen.getByText(/kept in this file · World Anvil sends none back/))
        .toBeDefined());
  });

  test("adding one writes the slug into this article's own frontmatter", async () => {
    const { sent } = mounted([parent()], {}, wed());
    await userEvent.click(screen.getByRole("button", { name: "more" }));
    await userEvent.selectOptions(
      screen.getByLabelText("Add a spouse"), "melissa-i");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PUT");
    expect(sent[0].url).toBe("/api/entities/adrian-i/spouses");
    expect(sent[0].body).toEqual({ slugs: ["melissa-i"] });
  });

  test("a second one is added to the first rather than replacing it", async () => {
    const { sent } = mounted([], {}, wed("melissa-i"));
    await waitFor(() => expect(screen.getByText("Spouse")).toBeDefined());
    await userEvent.selectOptions(
      screen.getByLabelText("Add a spouse"), "aldwin-i");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ slugs: ["melissa-i", "aldwin-i"] });
  });

  test("and removing one leaves the others alone", async () => {
    const { sent } = mounted([], {}, wed("melissa-i", "aldwin-i"));
    await waitFor(() => expect(screen.getByText("Spouses")).toBeDefined());
    await userEvent.selectOptions(
      screen.getByLabelText("Married to Melissa I"), "");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ slugs: ["aldwin-i"] });
  });

  test("somebody already married is not offered again", async () => {
    mounted([], {}, wed("melissa-i"));
    await waitFor(() => expect(screen.getByText("Spouse")).toBeDefined());
    const offered = Array.from(
      (screen.getByLabelText("Add a spouse") as HTMLSelectElement).options,
    ).map((o) => o.textContent);
    expect(offered).not.toContain("Melissa I");
    expect(offered).toContain("Aldwin I");
  });

  test("and neither is the article itself", async () => {
    mounted([], {}, wed());
    await userEvent.click(
      screen.getByRole("button", { name: "add a parent or a spouse" }));
    const offered = Array.from(
      (screen.getByLabelText("Add a spouse") as HTMLSelectElement).options,
    ).map((o) => o.textContent);
    expect(offered).not.toContain("Adrian I");
  });
});

import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Chronology from "./Chronology";
import type { ChronologyEntry } from "./api";

/**
 * The timeline, read out of the markdown that owns it.
 *
 * The division is the point: dates and prose belong to
 * World_Chronology.md and are not editable here, while the title an
 * entry carries on the timeline and how significant it is belong to the editor.
 *
 * An untitled entry is the one that must not go out. Its title is cut from the
 * first sentence for display, and pushing that would put a sentence fragment on
 * the site as the name of an event.
 */

function entry(over: Partial<ChronologyEntry> = {}): ChronologyEntry {
  return {
    key: "0492-197",
    year: 492,
    month: "Octavo",
    day_start: 23,
    day_end: null,
    day_of_year: 219,
    heading: "23 Octavo, CE 492",
    body: "The Joining.",
    words: 40,
    title: "The Joining",
    titled: true,
    significance: 1,
    wa_id: "t-1",
    related: {},
    ...over,
  };
}

const linkChoices = {
  types: [{ id: "ty-1", title: "Disaster / Destruction" }],
  offered: {
    article: null, location: ["location"], species: ["species"],
    characters: ["person"], organizations: ["organization"],
  },
};

const articles = [
  { slug: "adrian", title: "Adrian", template: "person", wa_id: "p-1" },
  { slug: "bella", title: "Bella", template: "person", wa_id: "p-2" },
  { slug: "norland", title: "Norland", template: "organization", wa_id: "o-1" },
  { slug: "varkun", title: "Varkun", template: "location", wa_id: "l-1" },
  { slug: "draft", title: "Unmade", template: "person", wa_id: null },
];

function serving(entries: ChronologyEntry[], results: Record<string, unknown> = {}) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") {
      sent.push({
        url,
        method,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
    }
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (method === "GET" && url === "/api/chronology/links") return answer(linkChoices);
    if (method === "GET" && url === "/api/entities") {
      return answer({ entities: articles, folders: [], templates: [] });
    }
    if (method === "GET") {
      return answer({
        counts: {
          entries: entries.length,
          live: entries.filter((e) => e.wa_id).length,
          unpushed: entries.filter((e) => !e.wa_id).length,
          undated: 0,
          years: "CE 1 – CE 1016",
        },
        source: "meridia/_world/World_Chronology.md",
        calendar: {
          era: "CE",
          eraFirst: true,
          months: ["Primo", "Secundo", "Tertio", "Quarto", "Quinto",
                   "Sexto", "Septimo", "Octavo", "Nono", "Decimo"],
          days: 28,
        },
        timeline: "History (Timeline View)",
        timelineId: "tl-ce",
        entries,
      });
    }
    const patch = init?.body ? JSON.parse(String(init.body)) : {};
    return answer({ ...entries[0], ...patch, verified: true, failed: [], ...results });
  });
  return { fetcher, sent };
}

async function mounted(entries: ChronologyEntry[], results: Record<string, unknown> = {}) {
  const served = serving(entries, results);
  vi.stubGlobal("fetch", served.fetcher);
  render(<Chronology onClose={() => {}} />);
  await waitFor(() => expect(screen.queryByText(/Reading the chronology/)).toBeNull());
  return served;
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what the page says about the file", () => {
  test("names the file that owns the dates", async () => {
    await mounted([entry()]);
    expect(
      screen.getByText("meridia/_world/World_Chronology.md"),
    ).toBeDefined();
    expect(screen.getByText(/authoritative for them/)).toBeDefined();
  });

  test("counts what is not on the site, and only when there is some", async () => {
    await mounted([entry(), entry({ key: "b", wa_id: null, heading: "1 Tertio, CE 500" })]);
    expect(screen.getByText(/1 not pushed/)).toBeDefined();
    cleanup();
    await mounted([entry()]);
    expect(screen.queryByText(/not pushed/)).toBeNull();
  });

  test("the heading is shown as the file writes it", async () => {
    await mounted([entry()]);
    expect(screen.getByText("23 Octavo, CE 492")).toBeDefined();
  });
});

describe("filtering", () => {
  const rows = [
    entry(),
    entry({ key: "b", heading: "1 Tertio, CE 500", title: "Second", wa_id: null }),
    entry({
      key: "c", heading: "3 Nono, CE 685", title: "raids deny the coming winter",
      titled: false, wa_id: "t-3",
    }),
  ];

  test("everything, by default", async () => {
    await mounted(rows);
    expect(screen.getByText("The Joining")).toBeDefined();
    expect(screen.getByText("Second")).toBeDefined();
  });

  test("only what is not on the site", async () => {
    await mounted(rows);
    await userEvent.click(screen.getByRole("button", { name: "unpushed" }));
    expect(screen.getByText("Second")).toBeDefined();
    expect(screen.queryByText("The Joining")).toBeNull();
  });

  test("only what has no title of its own", async () => {
    await mounted(rows);
    await userEvent.click(screen.getByRole("button", { name: "untitled" }));
    expect(screen.getByText("raids deny the coming winter")).toBeDefined();
    expect(screen.queryByText("The Joining")).toBeNull();
  });

  test("a filter matching nothing says so", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "untitled" }));
    expect(screen.getByText("Nothing matches that filter.")).toBeDefined();
  });
});

describe("an entry with no title of its own", () => {
  const untitled = entry({
    titled: false, wa_id: null, title: "the storehouse is found",
  });

  test("is marked, and says why", async () => {
    await mounted([untitled]);
    expect(screen.getByText(/No title yet/)).toBeDefined();
    expect(screen.getByText(/will not be pushed until you set one/)).toBeDefined();
  });

  test("cannot be pushed", async () => {
    await mounted([untitled]);
    expect(screen.getByRole("button", { name: "Push entry" }))
      .toHaveProperty("disabled", true);
  });

  test("and a titled one can", async () => {
    await mounted([entry({ wa_id: null })]);
    expect(screen.getByRole("button", { name: "Push entry" }))
      .toHaveProperty("disabled", false);
  });
});

describe("editing what belongs to the timeline", () => {
  test("a title is edited in place and saved", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "The Joining" }));
    await userEvent.clear(screen.getByRole("textbox"));
    await userEvent.type(screen.getByRole("textbox"), "The Joining of Wei{Enter}");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].body).toEqual({ title: "The Joining of Wei" });
  });

  test("escape leaves it as it was, and sends nothing", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "The Joining" }));
    await userEvent.type(screen.getByRole("textbox"), " and more{Escape}");
    expect(sent).toEqual([]);
    expect(screen.getByRole("button", { name: "The Joining" })).toBeDefined();
  });

  test("significance is sent as a number, not as its label", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.selectOptions(screen.getByRole("combobox"), "0");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ significance: 0 });
  });
});

describe("sending an entry", () => {
  test("creating one asks first, and says it goes out public", async () => {
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent } = await mounted([entry({ wa_id: null })]);
    await userEvent.click(screen.getByRole("button", { name: "Push entry" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("POST");
    // Public by the author's choice: the world itself is private, so a
    // timeline entry reaches nobody until the world is opened.
    expect(String(asked.mock.calls[0][0])).toMatch(/It is public/);
  });

  test("answering no creates nothing", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await mounted([entry({ wa_id: null })]);
    await userEvent.click(screen.getByRole("button", { name: "Push entry" }));
    expect(sent).toEqual([]);
  });

  test("an entry already on the site is updated rather than created", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "Update site" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].url).toContain("/publish");
  });

  test("an update that did not land names the fields that failed", async () => {
    await mounted([entry()], { verified: false, failed: ["title", "significance"] });
    await userEvent.click(screen.getByRole("button", { name: "Update site" }));
    // Which entry it was, as well as which fields: the list is long enough
    // that a bare "did not land" names nothing.
    await waitFor(() =>
      expect(
        screen.getByText("23 Octavo, CE 492: title, significance did not land."),
      ).toBeDefined(),
    );
  });

  test("an update that landed says so on the button itself", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "Update site" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sent" })).toBeDefined());
  });
});

describe("when the chronology cannot be read", () => {
  test("says so in words, with no empty table behind it", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    render(<Chronology onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByText("The editor cannot reach its backend.")).toBeDefined(),
    );
    expect(screen.queryByText(/Nothing matches that filter/)).toBeNull();
  });
});

describe("the prose, which lives in the markdown", () => {
  test("is shown on the row and opens for editing", async () => {
    await mounted([entry()]);
    expect(screen.getByText("The Joining.")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.getByRole("textbox")).toHaveProperty("value", "The Joining.");
    expect(screen.getByText(/written into meridia\/_world/)).toBeDefined();
  });

  test("saving sends the text and nothing else", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.clear(screen.getByRole("textbox"));
    await userEvent.type(screen.getByRole("textbox"), "Rewritten.");
    await userEvent.click(screen.getByRole("button", { name: "Save the text" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].body).toEqual({ body: "Rewritten." });
  });

  test("text that has not changed cannot be saved", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.getByRole("button", { name: "Save the text" }))
      .toHaveProperty("disabled", true);
  });

  test("an entry emptied of text cannot be saved either", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.clear(screen.getByRole("textbox"));
    expect(screen.getByRole("button", { name: "Save the text" }))
      .toHaveProperty("disabled", true);
  });

  test("moving it to another month sends the whole date", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.selectOptions(screen.getByLabelText("month"), "Tertio");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ month: "Tertio", day_start: 23, year: 492 });
  });
});

describe("writing a new entry", () => {
  test("the form asks for a date and what happened", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    expect(screen.getByLabelText("day")).toBeDefined();
    expect(screen.getByLabelText("month")).toBeDefined();
    expect(screen.getByLabelText("year")).toBeDefined();
    expect(screen.getByLabelText("what happened")).toBeDefined();
  });

  test("and will not write one without both", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    const go = () => screen.getByRole("button", { name: "Add it" });
    expect(go()).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByLabelText("year"), "1016");
    expect(go()).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByLabelText("what happened"), "Something.");
    expect(go()).toHaveProperty("disabled", false);
  });

  test("sends the date and the prose", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    await userEvent.type(screen.getByLabelText("year"), "1016");
    await userEvent.selectOptions(screen.getByLabelText("month"), "Decimo");
    await userEvent.clear(screen.getByLabelText("day"));
    await userEvent.type(screen.getByLabelText("day"), "14");
    await userEvent.type(screen.getByLabelText("what happened"), "Something happened.");
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].method).toBe("POST");
    expect(sent[0].url).toBe("/api/chronology/ce");
    expect(sent[0].body).toEqual({
      year: 1016, month: "Decimo", day_start: 14, day_end: null,
      body: "Something happened.", title: undefined, significance: 2,
    });
  });

  test("says where the entry is going to be written", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    expect(screen.getByText(/where its date puts it/)).toBeDefined();
  });
});

describe("the fields a new entry has", () => {
  async function form() {
    const state = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    await userEvent.type(screen.getByLabelText("year"), "1016");
    await userEvent.type(screen.getByLabelText("what happened"), "It happened.");
    return state;
  }

  test("significance, defaulting to the one an entry gets anyway", async () => {
    await form();
    expect(screen.getByLabelText("significance")).toHaveProperty("value", "2");
  });

  test("and it is sent as a number", async () => {
    const { sent } = await form();
    await userEvent.selectOptions(screen.getByLabelText("significance"), "0");
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].body).toMatchObject({ significance: 0 });
  });

  test("a last day, for an entry that spans them", async () => {
    const { sent } = await form();
    await userEvent.type(screen.getByLabelText("last day"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].body).toMatchObject({ day_start: 1, day_end: 3 });
  });

  test("and one left empty means a single day, not a range of nothing", async () => {
    const { sent } = await form();
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].body).toMatchObject({ day_end: null });
  });

  test("a title, which the timeline needs and the markdown does not hold", async () => {
    const { sent } = await form();
    await userEvent.type(screen.getByLabelText("title"), "The Reckoning");
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].body).toMatchObject({ title: "The Reckoning" });
  });

  test("left empty, it says where the title will come from instead", async () => {
    await form();
    expect(
      screen.getByPlaceholderText(/cut from the first sentence if left empty/),
    ).toBeDefined();
  });
});

describe("an entry that spans days", () => {
  const spanning = entry({ day_end: 25, heading: "23-25 Octavo, CE 492" });

  test("shows its range where the date is edited", async () => {
    await mounted([spanning]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.getByLabelText("day")).toHaveProperty("value", "23");
    expect(screen.getByLabelText("last day")).toHaveProperty("value", "25");
  });

  test("a single day shows an empty range rather than a repeat of the day", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.getByLabelText("last day")).toHaveProperty("value", "");
  });

  test("widening it sends only the last day", async () => {
    const { sent } = await mounted([spanning]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    const to = screen.getByLabelText("last day");
    await userEvent.clear(to);
    await userEvent.type(to, "26");
    await userEvent.tab();
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ day_end: 26 });
  });

  test("emptying it clears the range on purpose, as null", async () => {
    const { sent } = await mounted([spanning]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.clear(screen.getByLabelText("last day"));
    await userEvent.tab();
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ day_end: null });
  });

  test("leaving it alone sends nothing, so a move keeps the range", async () => {
    const { sent } = await mounted([spanning]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.click(screen.getByLabelText("last day"));
    await userEvent.tab();
    expect(sent).toEqual([]);
  });

  test("and moving the month says nothing about the last day", async () => {
    const { sent } = await mounted([spanning]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.selectOptions(screen.getByLabelText("month"), "Tertio");
    await waitFor(() => expect(sent.length).toBe(1));
    expect("day_end" in (sent[0].body as object)).toBe(false);
  });
});

describe("a date the form cannot send", () => {
  async function form() {
    const state = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    await userEvent.type(screen.getByLabelText("year"), "1016");
    await userEvent.type(screen.getByLabelText("what happened"), "It happened.");
    return state;
  }

  test("a last day with no first one is refused, and said", async () => {
    await form();
    await userEvent.clear(screen.getByLabelText("day"));
    await userEvent.type(screen.getByLabelText("last day"), "9");
    expect(screen.getByText("A last day needs a first one.")).toBeDefined();
    expect(screen.getByRole("button", { name: "Add it" }))
      .toHaveProperty("disabled", true);
  });

  test("a range written backwards is refused before it is sent", async () => {
    const { sent } = await form();
    await userEvent.clear(screen.getByLabelText("day"));
    await userEvent.type(screen.getByLabelText("day"), "14");
    await userEvent.type(screen.getByLabelText("last day"), "9");
    expect(screen.getByText("The last day falls before the first.")).toBeDefined();
    expect(sent).toEqual([]);
  });

  test("a day past the end of a 28-day month is refused", async () => {
    await form();
    await userEvent.clear(screen.getByLabelText("day"));
    await userEvent.type(screen.getByLabelText("day"), "44");
    expect(screen.getByText("A month is 28 days.")).toBeDefined();
  });

  test("and a range inside the month is not complained about", async () => {
    await form();
    await userEvent.type(screen.getByLabelText("last day"), "3");
    expect(screen.queryByText(/needs a first one|falls before|28 days/)).toBeNull();
    expect(screen.getByRole("button", { name: "Add it" }))
      .toHaveProperty("disabled", false);
  });
});


describe("an entry's type and links", () => {
  const opened = async (entries = [entry()]) => {
    const served = await mounted(entries);
    await waitFor(() =>
      expect((screen.getByRole("button", { name: "links" }) as HTMLButtonElement).disabled)
        .toBe(false));
    await userEvent.click(screen.getByRole("button", { name: "links" }));
    return served;
  };

  test("sends only what was changed, each link with its id", async () => {
    const { sent } = await opened();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Type" }), "ty-1");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Characters" }), "p-1");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Location" }), "l-1");
    await userEvent.click(screen.getByRole("button", { name: "Save the links" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].body).toEqual({
      related: {
        type: { id: "ty-1", title: "Disaster / Destruction" },
        characters: [{ id: "p-1", title: "Adrian" }],
        location: { id: "l-1", title: "Varkun" },
      },
    });
  });

  test("each field is the whole list of its own kind, of what is on World Anvil", async () => {
    await opened();
    const offered = (name: string) =>
      [...(screen.getByRole("combobox", { name }) as HTMLSelectElement).options]
        .map((o) => o.text);
    // A drop-down of every one, never a box to type into.
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(offered("Characters")).toEqual(["add…", "Adrian", "Bella"]);
    expect(offered("Organizations")).toEqual(["add…", "Norland"]);
    expect(offered("Location")).toEqual(["(none)", "Varkun"]);
    // Any article at all, grouped by what it is.
    const related = screen.getByRole("combobox", { name: "Related article" });
    expect([...related.querySelectorAll("optgroup")].map((g) => g.label))
      .toEqual(["location", "organization", "person"]);
    expect(offered("Related article")).not.toContain("Unmade");
  });

  test("one already linked is not offered again", async () => {
    await opened([entry({ related: { characters: [{ id: "p-1", title: "Adrian" }] } })]);
    const left = [...(screen.getByRole("combobox", { name: "Characters" }) as HTMLSelectElement)
      .options].map((o) => o.text);
    expect(left).toEqual(["add…", "Bella"]);
  });

  test("a link taken off is sent as nothing, so it comes off the site", async () => {
    const { sent } = await opened([entry({
      related: { characters: [{ id: "p-1", title: "Adrian" }],
                 location: { id: "l-1", title: "Varkun" } },
    })]);
    await userEvent.click(screen.getByRole("button", { name: "take Adrian off" }));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Location" }), "");
    await userEvent.click(screen.getByRole("button", { name: "Save the links" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ related: { characters: [], location: null } });
  });

  test("nothing changed, nothing to save", async () => {
    await opened();
    expect((screen.getByRole("button", { name: "Save the links" }) as HTMLButtonElement)
      .disabled).toBe(true);
  });

  test("the row says what an entry is linked to", async () => {
    await mounted([entry({
      related: { type: { id: "ty-1", title: "Disaster / Destruction" },
                 organizations: [{ id: "o-1", title: "Norland" }] },
    })]);
    expect(screen.getByText(/Disaster \/ Destruction · Norland ·/)).toBeDefined();
  });
});

describe("the AD chronology works the same way", () => {
  const ad = (over: Partial<ChronologyEntry> = {}) => entry({
    key: "4279", year: 4279, month: null, day_start: null, day_end: null,
    day_of_year: null, heading: "4279 AD", title: "Births of Ravello Petros",
    body: "Births of Ravello Petros, on Dorinda.", wa_id: "ad-1", ...over,
  });

  async function onAd(entries: ChronologyEntry[]) {
    const sent: { url: string; method: string; body: unknown }[] = [];
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method !== "GET") {
        sent.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
        return answer({ ...entries[0], verified: true, failed: [] });
      }
      if (url === "/api/chronology/links") return answer(linkChoices);
      if (url === "/api/entities") return answer({ entities: articles, folders: [], templates: [] });
      const isAd = url === "/api/chronology/ad";
      return answer({
        counts: { entries: 1, live: 1, unpushed: 0, undated: isAd ? 6 : 0,
                  years: isAd ? "4279–4279 AD" : "CE 1–1016" },
        source: isAd ? "starverse/_world/Legacy_of_Meridia_chronology.md"
                     : "meridia/_world/World_Chronology.md",
        calendar: isAd ? { era: "AD", eraFirst: false, months: null, days: null }
                       : { era: "CE", eraFirst: true, months: ["Primo"], days: 28 },
        timeline: isAd ? "Legacy of Meridia" : "History (Timeline View)",
        timelineId: isAd ? "tl-ad" : "tl-ce",
        entries: isAd ? entries : [entry()],
      });
    }));
    render(<Chronology onClose={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Legacy of Meridia (AD)" }));
    await screen.findByText("Births of Ravello Petros");
    return sent;
  }

  test("it lists its own entries, and says where they go and what stays behind", async () => {
    await onAd([ad()]);
    expect(screen.getByText("starverse/_world/Legacy_of_Meridia_chronology.md")).toBeDefined();
    expect(screen.getByText("Legacy of Meridia")).toBeDefined();
    expect(screen.getByText(/6 undated entries stay in the file/)).toBeDefined();
  });

  test("an entry takes links there too", async () => {
    await onAd([ad()]);
    await userEvent.click(screen.getByRole("button", { name: "links" }));
    expect(screen.getByText("Characters")).toBeDefined();
  });

  test("a date is a year alone: moving one sends the year", async () => {
    const sent = await onAd([ad()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.queryByLabelText("month")).toBeNull();
    const year = screen.getByLabelText("year");
    await userEvent.clear(year);
    await userEvent.type(year, "4280");
    await userEvent.tab();
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].url).toBe("/api/chronology/ad/4279");
    expect(sent[0].body).toEqual({ year: 4280 });
  });

  test("a new entry asks for a year and nothing finer", async () => {
    const sent = await onAd([ad()]);
    await userEvent.click(screen.getByRole("button", { name: "New entry" }));
    expect(screen.queryByLabelText("day")).toBeNull();
    await userEvent.type(screen.getByLabelText("year"), "4300");
    await userEvent.type(screen.getByLabelText("what happened"), "Something happened.");
    await userEvent.click(screen.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].url).toBe("/api/chronology/ad");
    expect(sent[0].body).toMatchObject({ year: 4300, month: null, day_start: null });
  });

  test("an update goes to its own timeline's route", async () => {
    const sent = await onAd([ad()]);
    await userEvent.click(screen.getByRole("button", { name: "Update site" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0]).toMatchObject({ url: "/api/chronology/ad/4279/publish", method: "PATCH" });
  });
});

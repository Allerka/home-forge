import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import World from "./World";
import type { WorldStatus } from "./api";

/**
 * The world's own prose, which lives in three files rather than on the site
 * alone.
 *
 * It is edited here because it cannot be edited anywhere else: these files are
 * not entities, so they never appear in the article list and the text search
 * marks them as files it cannot open.
 *
 * Saving writes the file; pushing sends it. Two presses, for the same reason an
 * article has two. Pulling overwrites the files, so it asks first when there is
 * anything to lose.
 */
/** The era block as the backend sends it: World Anvil's keys, this tool's
 *  labels, and the calendar's own months so a month number has a name. */
function era(over: Partial<WorldStatus["settings"][number]> = {}) {
  const field = (key: string, label: string, kind: string, value: string,
                 choices: string[] = []) => ({
    key, label, kind, note: "", choices, loose: false, value, shown: value,
    empty: value === "",
  });
  return {
    group: "era",
    title: "Era and calendar",
    blurb: "How World Anvil names and dates this world's years.",
    fields: [
      field("timePosAbbr", "Its abbreviation", "line", "CE"),
      field("timeCurrentYear", "Current year", "line", "1016"),
      field("timeCurrentMonth", "Current month", "month", ""),
      field("timeCurrentDay", "Current day", "number", ""),
      field("defaultCalendar", "Calendar", "calendar", ""),
    ],
    months: [
      { place: 1, name: "Primo", days: 28 },
      { place: 2, name: "Secundo", days: 28 },
      { place: 3, name: "Tertio", days: 28 },
    ],
    calendars: [{ id: "100517", title: "Common Era" }],
    ...over,
  };
}

/** A second group, holding the kinds the era block has none of. */
function advanced() {
  return {
    ...era({ group: "display", title: "What a reader is shown", blurb: "Bits." }),
    fields: [
      { key: "openSecrets", label: "Secrets are open", kind: "switch",
        note: "", choices: [], loose: false, value: "false", shown: "off",
        empty: false },
      { key: "displayToC", label: "Table of contents", kind: "switch",
        note: "", choices: [], loose: true, value: "true", shown: "on",
        empty: false },
      { key: "placementToc", label: "…placed", kind: "choice", note: "",
        choices: ["left", "center", "right"], loose: false, value: "left",
        shown: "left", empty: false },
      { key: "state", label: "Visibility", kind: "read",
        note: "It belongs on the site.", choices: [], loose: false,
        value: "private", shown: "private", empty: false },
    ],
  };
}

function world(over: Partial<WorldStatus> = {}): WorldStatus {
  return {
    title: "Meridia",
    url: "https://example.invalid/w/meridia",
    settings: [era()],
    groups: [
      {
        group: "foundation", file: "meridia/_world/Meridia_world_foundation.md",
        title: "Meridia — World Foundation", present: true,
        fields: [
          { label: "Goal", key: "foundationGoal", words: 36,
            text: "A detailed world to play in." },
          { label: "Tone", key: "foundationThemeTone", words: 166,
            text: "Optimism at war with brutality." },
        ],
      },
    ],
    changed: [],
    refused: [],
    unknown: {},
    ...over,
  };
}

function serving(body: WorldStatus, after?: WorldStatus) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    // The front page's list has a panel of its own on this page.
    if (url === "/api/homepage" && method === "GET") {
      return Promise.resolve(new Response(JSON.stringify({
        enabled: true, count: 10, block: "homepageContent1",
        blocks: ["homepageContent1", "homepageContent2", "homepageContent3",
                 "homepageContent4"],
        most: 50,
      }), { status: 200 }));
    }
    if (method !== "GET") {
      sent.push({
        url, method,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
    }
    return Promise.resolve(new Response(
      JSON.stringify(method === "GET" ? body : (after ?? body)), { status: 200 }));
  });
  return sent;
}

async function ready(body = world(), after?: WorldStatus) {
  const sent = serving(body, after);
  render(<World onClose={() => {}} />);
  await waitFor(() => expect(screen.getByText(/the prose behind/)).toBeDefined());
  return { sent };
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // Box heights live in local storage, so one test's drag is not the next
  // test's starting point.
  window.localStorage.clear();
});

describe("what it shows", () => {
  test("each group, its file, and what each field weighs", async () => {
    await ready();
    expect(screen.getByText("Meridia — World Foundation")).toBeDefined();
    expect(screen.getByText(/Meridia_world_foundation.md/)).toBeDefined();
    expect(screen.getByText("166 words")).toBeDefined();
  });

  test("a field both sides agree on says so", async () => {
    await ready();
    expect(screen.getAllByText("matches the site").length).toBe(2);
  });

  test("and its text is there to edit, not just counted", async () => {
    await ready();
    expect(screen.getByLabelText("Goal"))
      .toHaveProperty("value", "A detailed world to play in.");
  });

  test("a file not written yet is marked", async () => {
    const w = world();
    w.groups[0].present = false;
    await ready(w);
    expect(screen.getByText(/not written yet/)).toBeDefined();
  });

  test("a field saved but not sent says which it is", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }));
    expect(screen.getByText("saved, not sent yet")).toBeDefined();
  });

  test("a field the file empties is called that, not a change of length", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 0, remote: 36, emptying: true }],
    }));
    expect(screen.getByText("the file empties it")).toBeDefined();
  });

  test("a field that cannot be sent back is held, and says why", async () => {
    await ready(world({
      refused: [{ key: "settingRules", label: "Rules",
                  refused: "an ordered list, which this tool's converter does not keep." }],
    }));
    expect(screen.getByText(/Held back: Rules/)).toBeDefined();
    expect(screen.getByText(/ordered list/)).toBeDefined();
  });

  test("a heading naming no field is reported rather than lost quietly", async () => {
    await ready(world({ unknown: { foundation: ["Notes To Self"] } }));
    expect(screen.getByText(/Notes To Self/)).toBeDefined();
    expect(screen.getByText(/naming no field/)).toBeDefined();
  });
});

describe("editing it", () => {
  async function typed(into = "Goal", text = " More.") {
    const state = await ready();
    await userEvent.type(screen.getByLabelText(into), text);
    return state;
  }

  test("a field is a box with the file's text in it", async () => {
    await ready();
    expect(screen.getByLabelText("Tone"))
      .toHaveProperty("value", "Optimism at war with brutality.");
  });

  test("typing marks it unsaved and offers to write the file", async () => {
    await typed();
    expect(screen.getByText("unsaved")).toBeDefined();
    expect(screen.getByRole("button", { name: /Save 1 to the file/ })).toBeDefined();
  });

  test("nothing typed means nothing to save", async () => {
    await ready();
    expect(screen.queryByRole("button", { name: /Save \d+ to the file/ })).toBeNull();
  });

  test("saving sends only the fields that changed", async () => {
    const { sent } = await typed();
    await userEvent.click(screen.getByRole("button", { name: /Save 1 to the file/ }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PUT");
    expect(sent[0].url).toBe("/api/world/foundation");
    expect(sent[0].body).toEqual({
      values: { foundationGoal: "A detailed world to play in. More." },
    });
  });

  test("and says so, then stops calling it unsaved", async () => {
    await typed();
    await userEvent.click(screen.getByRole("button", { name: /Save 1 to the file/ }));
    await waitFor(() =>
      expect(screen.getByText("Saved 1 field to the file.")).toBeDefined());
    expect(screen.queryByText("unsaved")).toBeNull();
  });

  test("two fields edited save together, as one file", async () => {
    const { sent } = await typed();
    await userEvent.type(screen.getByLabelText("Tone"), " Also.");
    await userEvent.click(screen.getByRole("button", { name: /Save 2 to the file/ }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(Object.keys((sent[0].body as { values: object }).values)).toEqual(
      ["foundationGoal", "foundationThemeTone"]);
  });

  test("unsaved text is not thrown away by a pull without asking", async () => {
    const asked = vi.fn((_m?: string) => false);
    vi.stubGlobal("confirm", asked);
    const { sent } = await typed();
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    expect(String(asked.mock.calls[0][0])).toMatch(/unsaved text/);
    expect(sent).toEqual([]);
  });

  test("nor by a push", async () => {
    const asked = vi.fn((_m?: string) => false);
    vi.stubGlobal("confirm", asked);
    const { sent } = await typed();
    await userEvent.click(screen.getByRole("button", { name: /Push 0 changes/ }))
      .catch(() => {});
    expect(sent).toEqual([]);
  });

  test("a refusal from the backend is shown and the text kept", async () => {
    const state = await ready();
    vi.stubGlobal("fetch", (_url: string, init?: RequestInit) =>
      (init?.method ?? "GET") === "PUT"
        ? Promise.resolve(new Response(
            JSON.stringify({ detail: "not a world field: nonsense" }),
            { status: 409 }))
        : Promise.resolve(new Response(JSON.stringify(world()), { status: 200 })));
    await userEvent.type(screen.getByLabelText("Goal"), " More.");
    await userEvent.click(screen.getByRole("button", { name: /Save 1 to the file/ }));
    await waitFor(() =>
      expect(screen.getByText("not a world field: nonsense")).toBeDefined());
    expect(screen.getByLabelText("Goal"))
      .toHaveProperty("value", "A detailed world to play in. More.");
    expect(state.sent).toBeDefined();
  });
});

describe("the size of a box", () => {
  const long = () => {
    const w = world();
    w.groups[0].fields[0].text = "x".repeat(600);
    w.groups[0].fields[1].text = "short";
    return w;
  };

  test("is taken from how far the text wraps, not how many newlines it has", async () => {
    await ready(long());
    const tall = Number(screen.getByLabelText("Goal").getAttribute("rows"));
    const small = Number(screen.getByLabelText("Tone").getAttribute("rows"));
    expect(tall).toBeGreaterThan(small);
    expect(small).toBeGreaterThanOrEqual(4);
  });

  test("never smaller than a few lines, however little is in it", async () => {
    const w = world();
    w.groups[0].fields[0].text = "";
    await ready(w);
    expect(Number(screen.getByLabelText("Goal").getAttribute("rows")))
      .toBeGreaterThanOrEqual(4);
  });

  test("and never so tall it takes the whole page", async () => {
    const w = world();
    w.groups[0].fields[0].text = "x".repeat(20000);
    await ready(w);
    expect(Number(screen.getByLabelText("Goal").getAttribute("rows")))
      .toBeLessThanOrEqual(24);
  });

  test("a size dragged to before is used in place of the guess", async () => {
    window.localStorage.setItem(
      "meridia.worldFieldHeights", JSON.stringify({ foundationGoal: 420 }));
    await ready();
    expect(screen.getByLabelText("Goal").style.height).toBe("420px");
    // The one nobody resized still goes by its text.
    expect(screen.getByLabelText("Tone").style.height).toBe("");
    expect(screen.getByLabelText("Tone").getAttribute("rows")).not.toBeNull();
  });

  test("a stored size of the wrong shape is ignored rather than rendered", async () => {
    window.localStorage.setItem("meridia.worldFieldHeights", "[1,2,3]");
    await ready();
    expect(screen.getByLabelText("Goal").style.height).toBe("");
  });

  test("a box let go of at a new size is remembered", async () => {
    await ready();
    const box = screen.getByLabelText("Goal");
    // jsdom lays nothing out, so the height it would have measured is set here.
    Object.defineProperty(box, "offsetHeight", { value: 275, configurable: true });
    await userEvent.click(box);
    await userEvent.tab();
    await waitFor(() =>
      expect(JSON.parse(
        window.localStorage.getItem("meridia.worldFieldHeights") ?? "{}",
      )).toEqual({ foundationGoal: 275 }));
  });

  test("and is applied without asking the backend again", async () => {
    const { sent } = await ready();
    const box = screen.getByLabelText("Goal");
    Object.defineProperty(box, "offsetHeight", { value: 275, configurable: true });
    await userEvent.click(box);
    await userEvent.tab();
    await waitFor(() => expect(screen.getByLabelText("Goal").style.height)
      .toBe("275px"));
    expect(sent).toEqual([]);
  });

  test("a size that did not really change is not written again", async () => {
    window.localStorage.setItem(
      "meridia.worldFieldHeights", JSON.stringify({ foundationGoal: 275 }));
    await ready();
    const box = screen.getByLabelText("Goal");
    Object.defineProperty(box, "offsetHeight", { value: 276, configurable: true });
    await userEvent.click(box);
    await userEvent.tab();
    expect(JSON.parse(
      window.localStorage.getItem("meridia.worldFieldHeights") ?? "{}",
    )).toEqual({ foundationGoal: 275 });
  });
});

describe("the world's own settings", () => {
  /**
   * These have no file behind them, so the site is the only copy and a change
   * goes straight there. Each one carries the value the page was shown, and
   * the backend drops it if the site has moved since — which is the whole
   * reason the page sends `was` alongside `now`.
   */
  test("a month is offered by name, not as a number to guess at", async () => {
    await ready();
    const picker = screen.getByLabelText("Current month") as HTMLSelectElement;
    expect([...picker.options].map((o) => o.textContent))
      .toEqual(["not set", "1 — Primo (28 days)", "2 — Secundo (28 days)",
                "3 — Tertio (28 days)"]);
  });

  test("a calendar the world is not pointed at is said out loud", async () => {
    await ready();
    // Named, so it is a thing to choose rather than a thing to go looking for.
    expect(screen.getByText(/No calendar is chosen/).textContent)
      .toMatch(/Common Era/);
  });

  test("and nothing is said when it is pointed at one", async () => {
    const w = world();
    const calendar = w.settings[0].fields.find((f) => f.kind === "calendar")!;
    calendar.value = "100517";
    calendar.empty = false;
    await ready(w);
    expect(screen.queryByText(/No calendar is chosen/)).toBeNull();
  });

  test("nothing changed means no button to press", async () => {
    await ready();
    expect(screen.queryByRole("button", { name: /Send \d+ to World Anvil/ }))
      .toBeNull();
  });

  test("a change sends what was typed and what the page was shown", async () => {
    const { sent } = await ready(world(), world({
      sent: [{ key: "timeCurrentMonth", label: "Current month" }],
      held: [], unchanged: [], notKept: [], verified: true,
    }));
    await userEvent.selectOptions(screen.getByLabelText("Current month"), "3");
    await userEvent.click(
      screen.getByRole("button", { name: "Send 1 to World Anvil" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].url).toBe("/api/world/settings");
    expect(sent[0].body).toEqual({
      changes: { timeCurrentMonth: { was: "", now: "3" } },
    });
    await waitFor(() =>
      expect(screen.getByText(/Sent Current month/)).toBeDefined());
  });

  /** The settings with one long-text setting, which is the kind that is a box. */
  const withBlurb = () => world({
    settings: [era({
      group: "identity", title: "What the world is called", blurb: "Names.",
      fields: [{ key: "description", label: "Description", kind: "text",
                 note: "", choices: [], loose: false, value: "A world.",
                 shown: "A world.", empty: false }],
    })],
  });

  test("a long-text setting opens at a size it was dragged to before", async () => {
    window.localStorage.setItem("meridia.worldSetting.description", "180");
    await ready(withBlurb());
    expect(screen.getByLabelText("Description").style.height).toBe("180px");
  });

  test("and one let go of at a new size is remembered", async () => {
    window.localStorage.removeItem("meridia.worldSetting.description");
    await ready(withBlurb());
    const box = screen.getByLabelText("Description");
    expect(box.getAttribute("rows")).toBe("3");
    // jsdom lays nothing out, so the height it would have measured is set here.
    Object.defineProperty(box, "offsetHeight", { value: 240, configurable: true });
    await userEvent.click(box);
    await userEvent.tab();
    await waitFor(() => expect(
      window.localStorage.getItem("meridia.worldSetting.description")).toBe("240"));
    expect(screen.getByLabelText("Description").style.height).toBe("240px");
  });

  test("a value that moved on the site is reported, not written over", async () => {
    await ready(world(), world({
      sent: [], unchanged: [], notKept: [], verified: true,
      held: [{ key: "timeCurrentYear", label: "Current year",
               why: "it changed on World Anvil since this page read it" }],
    }));
    await userEvent.clear(screen.getByLabelText("Current year"));
    await userEvent.type(screen.getByLabelText("Current year"), "1017");
    await userEvent.click(
      screen.getByRole("button", { name: "Send 1 to World Anvil" }));
    await waitFor(() =>
      expect(screen.getByText(/Current year was held back/)).toBeDefined());
  });

  test("a switch reads as on or off, and sends the word", async () => {
    const { sent } = await ready(world({ settings: [era(), advanced()] }),
                                 world({ sent: [], held: [], unchanged: [],
                                         notKept: [], verified: true }));
    expect(screen.getByLabelText("Secrets are open"))
      .toHaveProperty("checked", false);
    await userEvent.click(screen.getByLabelText("Secrets are open"));
    await userEvent.click(
      screen.getByRole("button", { name: "Send 1 to World Anvil" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({
      changes: { openSecrets: { was: "false", now: "true" } },
    });
  });

  test("a field World Anvil declares nowhere says so", async () => {
    await ready(world({ settings: [era(), advanced()] }));
    expect(screen.getByTitle(/declares it nowhere/)).toBeDefined();
  });

  test("a field this tool will not change has no box to type in", async () => {
    await ready(world({ settings: [era(), advanced()] }));
    // Shown, with its reason. A label pointing at no input would be worse
    // than no label.
    expect(screen.getByText("Visibility")).toBeDefined();
    expect(screen.getByText("It belongs on the site.")).toBeDefined();
    expect(screen.queryByLabelText("Visibility")).toBeNull();
  });

  test("and a change the site did not keep is not called sent", async () => {
    await ready(world(), world({
      sent: [], held: [], unchanged: [], verified: false,
      notKept: [{ key: "timeCurrentDay", label: "Current day" }],
    }));
    await userEvent.type(screen.getByLabelText("Current day"), "7");
    await userEvent.click(
      screen.getByRole("button", { name: "Send 1 to World Anvil" }));
    await waitFor(() =>
      expect(screen.getByText(/did not keep Current day/)).toBeDefined());
  });
});

describe("moving it", () => {
  test("nothing to send means nothing to press", async () => {
    await ready();
    expect(screen.getByRole("button", { name: /Push 0 changes/ }))
      .toHaveProperty("disabled", true);
  });

  test("pushing sends what the files say", async () => {
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ pushed: ["foundationGoal"], failed: [], verified: true }));
    await userEvent.click(screen.getByRole("button", { name: /Push 1 change/ }));
    await waitFor(() => expect(sent.map((r) => r.method + " " + r.url)).toContain("POST /api/world/push"));
    await waitFor(() => expect(screen.getByText("Sent 1 field.")).toBeDefined());
  });

  test("a push the site did not keep names the field", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ pushed: [], failed: ["foundationGoal"], verified: false }));
    await userEvent.click(screen.getByRole("button", { name: /Push 1 change/ }));
    await waitFor(() =>
      expect(screen.getByText(/did not keep foundationGoal/)).toBeDefined());
  });

  test("pulling over local changes asks first", async () => {
    const asked = vi.fn((_m?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ written: ["foundation"] }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    expect(String(asked.mock.calls[0][0])).toMatch(/local changes would go/);
    await waitFor(() => expect(sent.map((r) => r.method + " " + r.url)).toContain("POST /api/world/pull"));
  });

  test("and answering no pulls nothing", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    expect(sent).toEqual([]);
  });

  test("pulling with nothing local to lose does not ask", async () => {
    const asked = vi.fn((_m?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent } = await ready(world(), world({ written: [] }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    await waitFor(() => expect(sent.map((r) => r.method + " " + r.url)).toContain("POST /api/world/pull"));
    expect(asked).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(screen.getByText(/already said what the site says/)).toBeDefined());
  });
});

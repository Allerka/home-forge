import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LegacyChronology from "./LegacyChronology";
import type { LegacyChronologyEntry } from "./api";

/**
 * The AD chronology for Legacy of Meridia. Its prose is read and edited the
 * way the Common Era entries are, and written into the markdown that owns it.
 */

function entry(over: Partial<LegacyChronologyEntry> = {}): LegacyChronologyEntry {
  return {
    key: "4294",
    year: 4294,
    heading: "4294 AD",
    body: "Tamsin Marlow buys the Silver Gull.",
    words: 6,
    title: "Tamsin buys the Silver Gull",
    titled: true,
    significance: 4,
    wa_id: "h-1",
    ...over,
  };
}

function serving(entries: LegacyChronologyEntry[]) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    if (method !== "GET") sent.push({ url, method, body });
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (method === "GET") {
      return answer({
        counts: {
          entries: entries.length,
          live: entries.filter((e) => e.wa_id).length,
          unpushed: entries.filter((e) => !e.wa_id).length,
          undated: 0,
          years: "4191–4306 AD",
        },
        source: "starverse/_world/Legacy_of_Meridia_chronology.md",
        timeline: "Legacy of Meridia",
        timelineId: "t-ad",
        entries,
      });
    }
    return answer({ ...entries[0], ...(body ?? {}) });
  });
  return { fetcher, sent };
}

async function mounted(entries: LegacyChronologyEntry[]) {
  const served = serving(entries);
  vi.stubGlobal("fetch", served.fetcher);
  render(<LegacyChronology />);
  await waitFor(() => expect(screen.queryByText(/Reading the chronology/)).toBeNull());
  return served;
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the prose of an AD entry", () => {
  test("opens in full for reading and editing", async () => {
    await mounted([entry()]);
    expect(screen.getByText("6 words")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    expect(screen.getByRole("textbox"))
      .toHaveProperty("value", "Tamsin Marlow buys the Silver Gull.");
  });

  test("saving sends the text and nothing else", async () => {
    const { sent } = await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    await userEvent.clear(screen.getByRole("textbox"));
    await userEvent.type(screen.getByRole("textbox"), "Rewritten.");
    await userEvent.click(screen.getByRole("button", { name: "Save the text" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].url).toBe("/api/legacy-chronology/4294");
    expect(sent[0].body).toEqual({ body: "Rewritten." });
  });

  test("unchanged or emptied text cannot be saved", async () => {
    await mounted([entry()]);
    await userEvent.click(screen.getByRole("button", { name: "text" }));
    const save = screen.getByRole("button", { name: "Save the text" });
    expect(save).toHaveProperty("disabled", true);
    await userEvent.clear(screen.getByRole("textbox"));
    expect(save).toHaveProperty("disabled", true);
  });
});

describe("the filters", () => {
  test("narrow the list to what is not on World Anvil, or not titled", async () => {
    await mounted([
      entry(),
      entry({ key: "4306", heading: "4306 AD", title: "The Fall", wa_id: null }),
      entry({ key: "4279", heading: "4279 AD", title: "Births", titled: false }),
    ]);
    await userEvent.click(screen.getByRole("button", { name: "unpushed" }));
    expect(screen.getByText("The Fall")).toBeDefined();
    expect(screen.queryByText("Tamsin buys the Silver Gull")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "untitled" }));
    expect(screen.getByText("Births")).toBeDefined();
    expect(screen.queryByText("The Fall")).toBeNull();
  });
});

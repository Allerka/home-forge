import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SearchResults from "./SearchResults";
import type { SearchHit } from "./api";

/**
 * Searching the whole corpus, entities and everything else.
 *
 * A query reads every file, so it waits for a pause in the typing and drops the
 * answer to a query that has already been replaced — a slow early result
 * arriving late would otherwise overwrite the one that was asked for last.
 *
 * The grouping matters as much as the hits. An origin draft is superseded and a
 * reference file is not an entity at all, and either read as an article would
 * send somebody to edit the wrong thing.
 */

function hit(over: Partial<SearchHit> = {}): SearchHit {
  return {
    slug: "norland",
    title: "Norland",
    folder: "meridia/nations/norland",
    template: "organization",
    kind: "entity",
    total: 3,
    matches: [{ field: "history", snippet: "…the Barony of Eastmarch…", count: 2 }],
    ...over,
  };
}

function serving(results: SearchHit[] = [hit()]) {
  const asked: string[] = [];
  const fetcher = vi.fn((url: string) => {
    asked.push(url);
    return Promise.resolve(
      new Response(
        JSON.stringify({ query: "x", results, entities: results.length, truncated: false }),
        { status: 200 },
      ),
    );
  });
  return { fetcher, asked };
}

function mounted(query: string, results?: SearchHit[]) {
  const served = serving(results);
  vi.stubGlobal("fetch", served.fetcher);
  const onOpen = vi.fn();
  const view = render(<SearchResults query={query} onOpen={onOpen} />);
  return { ...served, onOpen, view };
}

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  vi.useRealTimers();
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("when it asks at all", () => {
  test("not for a single letter", async () => {
    const { asked } = mounted("d");
    await vi.advanceTimersByTimeAsync(500);
    expect(asked).toEqual([]);
  });

  test("and not until the typing pauses", async () => {
    const { asked } = mounted("norland");
    await vi.advanceTimersByTimeAsync(100);
    expect(asked).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(asked.length).toBe(1);
  });

  test("a query still being typed asks once, for the last of it", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const { rerender } = render(<SearchResults query="dor" onOpen={() => {}} />);
    for (const q of ["dora", "doram", "norland"]) {
      await vi.advanceTimersByTimeAsync(80);
      rerender(<SearchResults query={q} onOpen={() => {}} />);
    }
    await vi.advanceTimersByTimeAsync(300);
    expect(served.asked.length).toBe(1);
    expect(served.asked[0]).toContain("q=norland");
  });

  test("a query with a slash or an apostrophe in it survives the trip", async () => {
    const { asked } = mounted("shen-dao / order");
    await vi.advanceTimersByTimeAsync(300);
    expect(decodeURIComponent(asked[0].split("q=")[1])).toBe("shen-dao / order");
  });

  test("clearing the box puts the results away without asking again", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const { rerender } = render(<SearchResults query="norland" onOpen={() => {}} />);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    rerender(<SearchResults query="" onOpen={() => {}} />);
    expect(screen.queryByText("Norland")).toBeNull();
    expect(served.asked.length).toBe(1);
  });
});

describe("what comes back", () => {
  test("an article is opened by clicking it", async () => {
    const { onOpen } = mounted("norland");
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Norland"));
    expect(onOpen).toHaveBeenCalledWith("norland");
  });

  test("the three kinds are kept apart, and counted", async () => {
    mounted("eastmarch", [
      hit(),
      hit({ kind: "origin", title: "Seven Families", slug: "seven", compiled: true }),
      hit({
        kind: "reference", title: "This Day", slug: null,
        folder: "meridia/_world",
      }),
    ]);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("Articles (1)")).toBeDefined());
    expect(screen.getByText("Superseded drafts (1)")).toBeDefined();
    expect(screen.getByText("Reference files (1)")).toBeDefined();
    expect(screen.getByText(/canon wins/)).toBeDefined();
  });

  test("a group with nothing in it is not drawn", async () => {
    mounted("norland");
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("Articles (1)")).toBeDefined());
    expect(screen.queryByText(/Superseded drafts/)).toBeNull();
    expect(screen.queryByText(/Reference files/)).toBeNull();
  });

  test("a file that is not an entity cannot be opened", async () => {
    const { onOpen } = mounted("chronology", [
      hit({ kind: "reference", title: "This Day", slug: null }),
    ]);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("This Day")).toBeDefined());
    await userEvent.click(screen.getByText("This Day"));
    expect(onOpen).not.toHaveBeenCalled();
  });

  test("a draft that never became an article is marked", async () => {
    mounted("eastmarch", [
      hit({ kind: "origin", title: "Seven Families", compiled: false }),
    ]);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() =>
      expect(screen.getByText(/never compiled into an article/)).toBeDefined(),
    );
  });

  test("two fields are shown and the rest are counted", async () => {
    mounted("eastmarch", [
      hit({
        matches: [
          { field: "history", snippet: "one", count: 1 },
          { field: "culture", snippet: "two", count: 1 },
          { field: "laws", snippet: "three", count: 1 },
          { field: "military", snippet: "four", count: 1 },
        ],
      }),
    ]);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText("one")).toBeDefined());
    expect(screen.getByText("two")).toBeDefined();
    expect(screen.queryByText("three")).toBeNull();
    expect(screen.getByText(/and 2 more fields/)).toBeDefined();
  });

  test("one more field is not 'more fields'", async () => {
    mounted("eastmarch", [
      hit({
        matches: [
          { field: "history", snippet: "one", count: 1 },
          { field: "culture", snippet: "two", count: 1 },
          { field: "laws", snippet: "three", count: 1 },
        ],
      }),
    ]);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() => expect(screen.getByText(/and 1 more field$/)).toBeDefined());
  });

  test("nothing found names what was looked for", async () => {
    mounted("wormsign", []);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() =>
      expect(screen.getByText(/Nothing in the corpus holds/)).toBeDefined(),
    );
    expect(screen.getByText(/wormsign/)).toBeDefined();
  });
});

describe("when the search cannot run", () => {
  test("says it in words rather than as a TypeError", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    render(<SearchResults query="norland" onOpen={() => {}} />);
    await vi.advanceTimersByTimeAsync(300);
    await waitFor(() =>
      expect(screen.getByText("The editor cannot reach its backend.")).toBeDefined(),
    );
  });
});

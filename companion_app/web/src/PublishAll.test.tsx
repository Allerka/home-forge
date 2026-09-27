import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PublishAll from "./PublishAll";

/**
 * The page that reads and sends many articles at once.
 *
 * All of this is batching: it asks for a few articles at a time so it can say
 * where it has got to, merges what comes back, and stops early when World
 * Anvil has gone quiet. None of that existed until today and none of it could
 * be reached from the Python suite.
 */

/** A fetch that answers the two bulk endpoints from a script. */
function serving(script: {
  slugs: string[];
  planned?: (batch: string[]) => unknown;
  pushed?: (batch: string[]) => unknown;
  pullPlanned?: (batch: string[]) => unknown;
  pulled?: (batch: string[]) => unknown;
}) {
  const asked: { url: string; body: unknown }[] = [];
  const answer = (body: unknown) =>
    Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    asked.push({ url, body });

    if (url.startsWith("/api/publish/candidates")) {
      return answer({
        slugs: script.slugs,
        titles: Object.fromEntries(script.slugs.map((s) => [s, s.toUpperCase()])),
        tracked: script.slugs.length,
        changedLocally: script.slugs.length,
        scope: "changed",
        uncreated: [],
      });
    }
    if (url === "/api/publish/plan") {
      const batch = (body as { slugs: string[] }).slugs;
      return answer(
        script.planned?.(batch) ?? {
          scope: "named",
          considered: batch.length,
          tracked: script.slugs.length,
          changedLocally: script.slugs.length,
          entries: batch.map((slug) => ({
            slug,
            title: slug.toUpperCase(),
            template: "person",
            pending: 1,
            fields: ["history"],
            links: [],
            panel: false,
            properties: [],
            refused: [],
            conflict: null,
            blocked: [],
          })),
          unreadable: [],
          uncreated: [],
        },
      );
    }
    if (url === "/api/publish/pull/plan") {
      const batch = (body as { slugs: string[] }).slugs;
      return answer(
        script.pullPlanned?.(batch) ?? {
          considered: batch.length,
          asked: batch.length,
          entries: batch.map((slug) => ({
            slug,
            title: slug.toUpperCase(),
            sections: ["History"],
            rows: [],
            metadata: [],
            blank: [],
            composed: [],
            uncommitted: [],
          })),
          unreadable: [],
          coming: batch.length,
        },
      );
    }
    if (url === "/api/publish/pull") {
      const batch = (body as { slugs: string[] }).slugs;
      return answer(
        script.pulled?.(batch) ?? {
          pulled: batch.map((slug) => ({
            slug, pulled: ["History"], failed: [], kept: null, commit: null,
          })),
          failed: [],
          quiet: [],
          verified: true,
        },
      );
    }
    if (url === "/api/publish/push") {
      const batch = (body as { slugs: string[] }).slugs;
      return answer(
        script.pushed?.(batch) ?? {
          pushed: batch.map((slug) => ({
            slug, pushed: ["history"], failed: [], verified: true, commit: null,
          })),
          failed: [],
          skipped: [],
          verified: true,
        },
      );
    }
    return answer({});
  });
  return { fetcher, asked };
}

beforeEach(() => {
  vi.stubGlobal("confirm", () => true);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // The page keeps its check in local storage now, so one test's plan would
  // otherwise be the next one's starting point.
  window.localStorage.clear();
});

describe("reading many articles", () => {
  test("asks for them a few at a time rather than all at once", async () => {
    const { fetcher, asked } = serving({
      slugs: ["a", "b", "c", "d", "e", "f", "g"],
    });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/7 of 7 tracked articles read/)).toBeDefined(),
    );

    const plans = asked.filter((a) => a.url === "/api/publish/plan");
    expect(plans.length).toBe(2);
    expect((plans[0].body as { slugs: string[] }).slugs).toHaveLength(4);
    expect((plans[1].body as { slugs: string[] }).slugs).toHaveLength(3);
  });

  test("works out what to read before reading any of it", async () => {
    const { fetcher, asked } = serving({ slugs: ["a", "b"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(asked.length).toBeGreaterThan(1));
    expect(asked[0].url).toContain("/api/publish/candidates");
  });

  test("shows what it has found while it is still reading the rest", async () => {
    let release: (() => void) | null = null;
    const held = new Promise<void>((resolve) => (release = resolve));
    const { fetcher } = serving({ slugs: ["a", "b", "c", "d", "e"] });
    const slow = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/publish/plan" &&
          JSON.parse(String(init?.body)).slugs.includes("e")) {
        await held;
      }
      return fetcher(url, init);
    });
    vi.stubGlobal("fetch", slow);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    // The first batch is on screen while the second is still out.
    await waitFor(() => expect(screen.getByText("A")).toBeDefined());
    expect(screen.queryByText("E")).toBeNull();
    release!();
    await waitFor(() => expect(screen.getByText("E")).toBeDefined());
  });

  test("stops reading when World Anvil stops answering", async () => {
    const { fetcher, asked } = serving({
      slugs: ["a", "b", "c", "d", "e", "f", "g", "h"],
      planned: (batch) => ({
        scope: "named", considered: 1, tracked: 8, changedLocally: 8,
        entries: [], uncreated: [],
        unreadable: [{
          slug: batch[0], title: batch[0],
          reason: "World Anvil could not be reached while reading the article.",
        }],
      }),
    });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    // Said twice on purpose: once as the run's own error, once in the list of
    // what could not be read.
    await waitFor(() =>
      expect(screen.getAllByText(/could not be reached/).length).toBeGreaterThan(0),
    );
    // One batch tried, not all eight articles.
    expect(asked.filter((a) => a.url === "/api/publish/plan").length).toBe(1);
  });

  test("says plainly when nothing needs sending", async () => {
    const { fetcher } = serving({ slugs: [] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/nothing to send/)).toBeDefined(),
    );
  });
});

describe("sending many articles", () => {
  async function checkedPage(script: Parameters<typeof serving>[0]) {
    const served = serving(script);
    vi.stubGlobal("fetch", served.fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Push \d+ article/ })).toBeDefined(),
    );
    return served;
  }

  test("sends them a couple at a time and counts them off", async () => {
    const { asked } = await checkedPage({ slugs: ["a", "b", "c", "d", "e"] });
    await userEvent.click(screen.getByRole("button", { name: /^Push 5 article/ }));
    await waitFor(() =>
      expect(screen.getByText(/Pushed 5 articles/)).toBeDefined(),
    );

    const pushes = asked.filter((a) => a.url === "/api/publish/push");
    expect(pushes.length).toBe(3);
    expect((pushes[0].body as { slugs: string[] }).slugs).toEqual(["a", "b"]);
  });

  test("asks before sending anything", async () => {
    const asked = vi.fn(() => false);
    vi.stubGlobal("confirm", asked);
    const served = await checkedPage({ slugs: ["a", "b"] });
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    expect(asked).toHaveBeenCalled();
    expect(served.asked.some((a) => a.url === "/api/publish/push")).toBe(false);
  });

  test("a run that sends nothing is not called verified", async () => {
    const { asked } = await checkedPage({
      slugs: ["a", "b", "c", "d"],
      pushed: (batch) => ({
        pushed: [],
        failed: batch.map((slug) => ({
          slug, reason: "World Anvil could not be reached while sending.",
        })),
        skipped: [],
        verified: true,     // the backend used to say this of an empty run
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: /^Push 4 article/ }));
    await waitFor(() =>
      expect(screen.getByText(/Nothing was pushed/)).toBeDefined(),
    );
    expect(screen.queryByText(/all verified/)).toBeNull();
    // And it stopped rather than failing every article in turn.
    expect(asked.filter((a) => a.url === "/api/publish/push").length).toBe(1);
  });

  test("a partial failure is reported alongside what did land", async () => {
    await checkedPage({
      slugs: ["a", "b"],
      pushed: (batch) => ({
        pushed: [{
          slug: batch[0], pushed: ["history"], failed: ["culture"],
          verified: false, commit: null,
        }],
        failed: [],
        skipped: [],
        verified: false,
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    await waitFor(() =>
      expect(screen.getByText(/culture/)).toBeDefined(),
    );
    expect(screen.queryByText(/all verified/)).toBeNull();
  });
});

describe("articles that are not on World Anvil yet", () => {
  test("are listed rather than left out", async () => {
    const { fetcher } = serving({ slugs: ["a"] });
    const withNew = vi.fn((url: string, init?: RequestInit) => {
      if (url.startsWith("/api/publish/candidates")) {
        return Promise.resolve(new Response(JSON.stringify({
          slugs: ["a"], titles: { a: "A" }, tracked: 1, changedLocally: 1,
          scope: "changed",
          uncreated: [{ slug: "gravelmaw", title: "Gravelmaw", template: "species" }],
        }), { status: 200 }));
      }
      return fetcher(url, init);
    });
    vi.stubGlobal("fetch", withNew);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText("Gravelmaw")).toBeDefined());
    expect(screen.getByText(/exists here and not on World Anvil/)).toBeDefined();
    expect(
      screen.getByRole("button", { name: /Create 1 as private draft/ }),
    ).toBeDefined();
  });

  test("creating them is its own request, and asks first", async () => {
    const calls: string[] = [];
    const answering = vi.fn((url: string) => {
      calls.push(url);
      if (url.startsWith("/api/publish/candidates")) {
        return Promise.resolve(new Response(JSON.stringify({
          slugs: [], titles: {}, tracked: 0, changedLocally: 0, scope: "changed",
          uncreated: [{ slug: "gravelmaw", title: "Gravelmaw", template: "species" }],
        }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({
        created: [{ slug: "gravelmaw", wa_id: "new-id", state: "private" }],
        failed: [],
      }), { status: 200 }));
    });
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    vi.stubGlobal("fetch", answering);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);

    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText("Gravelmaw")).toBeDefined());
    await userEvent.click(
      screen.getByRole("button", { name: /Create 1 as private draft/ }),
    );

    await waitFor(() =>
      expect(calls).toContain("/api/publish/create"),
    );
    expect(asked).toHaveBeenCalled();
    expect(String(asked.mock.calls[0][0])).toMatch(/private draft/);
  });
});

describe("the other direction", () => {
  /**
   * A check works out what each file would send, so an article somebody
   * edited on the site reads as a conflict and nothing more. Knowing that
   * something differs is not knowing what differs, and the answer only
   * exists reading the other way round.
   */
  const conflicted = (slugs: string[]) => ({
    slugs,
    planned: (batch: string[]) => ({
      scope: "named", considered: batch.length, tracked: slugs.length,
      changedLocally: slugs.length,
      entries: batch.map((slug) => ({
        slug, title: slug.toUpperCase(), template: "person", pending: 0,
        fields: [], links: [], panel: false, properties: [], refused: [],
        conflict: { cached: "2026-09-01", live: "2026-09-20" }, blocked: [],
      })),
      unreadable: [], uncreated: [],
    }),
  });

  async function checked(script: Parameters<typeof serving>[0]) {
    const { fetcher, asked } = serving(script);
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/Changed on World Anvil since last read/))
        .toBeDefined());
    return { asked };
  }

  test("a conflict offers to say what the site holds", async () => {
    await checked(conflicted(["a", "b"]));
    expect(screen.getByRole("button", { name: "See what's different" }))
      .toBeDefined();
  });

  test("and asking names the fields, not just the articles", async () => {
    const { asked } = await checked(conflicted(["a", "b"]));
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByText(/World Anvil holds something newer on 2 articles/))
        .toBeDefined());
    // The whole point: the field name, and what kind of field it is.
    expect(screen.getAllByText(/History · the text of the section/).length)
      .toBe(2);
    const plans = asked.filter((a) => a.url === "/api/publish/pull/plan");
    expect((plans[0].body as { slugs: string[] }).slugs).toEqual(["a", "b"]);
  });

  test("only the conflicted articles are asked about", async () => {
    const { asked } = await checked({
      slugs: ["a", "b", "c"],
      planned: (batch: string[]) => ({
        scope: "named", considered: batch.length, tracked: 3, changedLocally: 3,
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), template: "person", pending: 0,
          fields: [], links: [], panel: false, properties: [], refused: [],
          conflict: slug === "b"
            ? { cached: "2026-09-01", live: "2026-09-20" } : null,
          blocked: [],
        })),
        unreadable: [], uncreated: [],
      }),
    });
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() => {
      const plans = asked.filter((a) => a.url === "/api/publish/pull/plan");
      expect((plans[0].body as { slugs: string[] }).slugs).toEqual(["b"]);
    });
  });

  test("one the file already matches is folded into a line that says why", async () => {
    await checked({
      ...conflicted(["a"]),
      pullPlanned: (batch: string[]) => ({
        considered: 1, asked: 1, coming: 0, unreadable: [],
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), sections: [], rows: [],
          metadata: [], blank: [], composed: [], uncommitted: [],
        })),
      }),
    });
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByText(/Nothing to bring back/)).toBeDefined());
    // Folded into one line that says why, rather than a row of its own with
    // a box nobody can tick.
    expect(screen.getByText(/1 other changed date on the site/)).toBeDefined();
    expect(screen.getByText(/moves the date without changing the text/))
      .toBeDefined();
    // No box of its own inside the panel; the page's own plan list still has
    // its checkboxes, which is why this looks only inside the panel.
    const panel = screen.getByText(/Nothing to bring back/).closest("div")!;
    expect(panel.querySelectorAll("input[type=checkbox]")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /^Write / })).toBeNull();
  });

  test("a field the site holds empty is named as kept, not pulled", async () => {
    await checked({
      ...conflicted(["a"]),
      pullPlanned: (batch: string[]) => ({
        considered: 1, asked: 1, coming: 1, unreadable: [],
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), sections: ["History"], rows: [],
          metadata: [], blank: ["Culture"], composed: [], uncommitted: [],
        })),
      }),
    });
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByText(/Empty on the site and kept here: Culture/))
        .toBeDefined());
  });

  test("pulling sends the chosen ones, a couple at a time", async () => {
    const { asked } = await checked(conflicted(["a", "b", "c"]));
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Write 3 / })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Write 3 / }));
    await waitFor(() =>
      expect(screen.getByText(/Pulled 3 articles/)).toBeDefined());
    const pulls = asked.filter((a) => a.url === "/api/publish/pull");
    expect(pulls.length).toBe(2);
    expect((pulls[0].body as { slugs: string[] }).slugs).toHaveLength(2);
    expect((pulls[1].body as { slugs: string[] }).slugs).toHaveLength(1);
  });

  test("and asks before writing over anything", async () => {
    const asked_ = vi.fn((_message?: string) => false);
    vi.stubGlobal("confirm", asked_);
    const { asked } = await checked(conflicted(["a"]));
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Write 1 / })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Write 1 / }));
    expect(String(asked_.mock.calls[0][0])).toMatch(/over the local copy/);
    expect(asked.filter((a) => a.url === "/api/publish/pull")).toEqual([]);
  });
});

describe("what the panel leads with", () => {
  /**
   * Most conflicts have nothing behind them. Opening an article in the World
   * Anvil editor saves it, which moves the date without changing a word, so
   * the check calls it a conflict and a pull would bring back nothing.
   * Listing seven articles where six say "no change" buries the one that
   * matters, which is what the first version of this did.
   */
  test("the one with something, ahead of the six without", async () => {
    const slugs = ["a", "b", "c"];
    const { fetcher } = serving({
      slugs,
      planned: (batch: string[]) => ({
        scope: "named", considered: batch.length, tracked: 3, changedLocally: 3,
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), template: "person", pending: 0,
          fields: [], links: [], panel: false, properties: [], refused: [],
          conflict: { cached: "2026-09-01", live: "2026-09-20" }, blocked: [],
        })),
        unreadable: [], uncreated: [],
      }),
      pullPlanned: (batch: string[]) => ({
        considered: batch.length, asked: batch.length, unreadable: [],
        coming: batch.includes("b") ? 1 : 0,
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(),
          sections: [], rows: [],
          metadata: slug === "b"
            ? [{ label: "icon", from: "ra-campfire", to: "ra-tree" }] : [],
          blank: [], composed: [], uncommitted: [],
        })),
      }),
    });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/Changed on World Anvil since last read/))
        .toBeDefined());
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));

    await waitFor(() =>
      expect(screen.getByText(/holds something newer on 1 article/))
        .toBeDefined());
    // Only the one with something gets a box.
    expect(screen.getAllByRole("checkbox").filter(
      (c) => (c as HTMLInputElement).checked).length).toBe(1);
    // And the other two are one line, with the reason.
    expect(screen.getByText(/2 others changed date on the site/)).toBeDefined();
  });

  test("a property says what it is now and what it would become", async () => {
    const { fetcher } = serving({
      slugs: ["a"],
      planned: (batch: string[]) => ({
        scope: "named", considered: 1, tracked: 1, changedLocally: 1,
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), template: "person", pending: 0,
          fields: [], links: [], panel: false, properties: [], refused: [],
          conflict: { cached: "2026-09-01", live: "2026-09-20" }, blocked: [],
        })),
        unreadable: [], uncreated: [],
      }),
      pullPlanned: (batch: string[]) => ({
        considered: 1, asked: 1, coming: 1, unreadable: [],
        entries: batch.map((slug) => ({
          slug, title: slug.toUpperCase(), sections: [], rows: [],
          metadata: [{ label: "icon", from: "ra-campfire", to: "ra-tree" }],
          blank: [], composed: [], uncommitted: [],
        })),
      }),
    });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/Changed on World Anvil since last read/))
        .toBeDefined());
    await userEvent.click(
      screen.getByRole("button", { name: "See what's different" }));
    // "icon" on its own told nobody anything, which is what was wrong with it.
    await waitFor(() =>
      expect(screen.getByText(/icon · ra-campfire → ra-tree/)).toBeDefined());
  });
});

describe("a check that outlives the page", () => {
  /**
   * A full check is a hundred and fifty requests and several minutes, and it
   * used to die the moment somebody clicked an article in the list beside it.
   * It is kept now — with the moment it was taken, because a check is only
   * true until somebody edits something, and nothing in the list would show
   * that it had gone stale.
   */
  async function checkedOnce() {
    const { fetcher } = serving({ slugs: ["a", "b"] });
    vi.stubGlobal("fetch", fetcher);
    const view = render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/2 of 2 tracked articles read/)).toBeDefined());
    return view;
  }

  test("comes back after the page is left and reopened", async () => {
    const view = await checkedOnce();
    view.unmount();

    const { fetcher } = serving({ slugs: ["a", "b"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    // Without pressing Check again.
    expect(screen.getByText(/2 of 2 tracked articles read/)).toBeDefined();
  });

  test("and says how old it is rather than passing for current", async () => {
    const view = await checkedOnce();
    view.unmount();
    const { fetcher } = serving({ slugs: ["a", "b"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    expect(screen.getByText(/Read just now/)).toBeDefined();
    expect(screen.getByText(/edited since, here or on World Anvil, is not in this/))
      .toBeDefined();
  });

  test("throwing it away leaves nothing behind", async () => {
    const view = await checkedOnce();
    view.unmount();
    const { fetcher } = serving({ slugs: ["a", "b"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "throw it away" }));
    expect(screen.queryByText(/tracked articles read/)).toBeNull();
    expect(window.localStorage.getItem("meridia.publishCheck")).toBeNull();
  });

  test("nothing is kept before a check has ever run", () => {
    const { fetcher } = serving({ slugs: ["a"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    expect(window.localStorage.getItem("meridia.publishCheck")).toBeNull();
    expect(screen.queryByText(/Read /)).toBeNull();
  });

  test("a stored value of the wrong shape is ignored, not rendered", () => {
    window.localStorage.setItem("meridia.publishCheck", '["not", "a", "check"]');
    const { fetcher } = serving({ slugs: ["a"] });
    vi.stubGlobal("fetch", fetcher);
    render(<PublishAll onClose={() => {}} onPushed={() => {}} />);
    expect(screen.queryByText(/tracked articles read/)).toBeNull();
  });
});

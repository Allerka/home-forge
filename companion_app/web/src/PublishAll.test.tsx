import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PublishAll from "./PublishAll";

/**
 * The page that reads and sends many articles at once.
 *
 * The work runs on the backend as a job, and this page starts it and watches
 * it. That is the point of it: the check used to be a loop in the page, and
 * leaving the page ended it. So a stand-in for the backend runs the job here,
 * one article for each time the page asks where it has got to.
 */

type Script = {
  slugs: string[];
  uncreated?: { slug: string; title: string; template: string }[];
  planned?: (slug: string) => unknown;
  pullPlanned?: (slug: string) => unknown;
  pulled?: (slug: string) => unknown;
  pushed?: (slug: string) => unknown;
  /** An article the job waits at until `release` is called. */
  holdAt?: string;
  /** What reading the categories again found, for a check of everything. */
  categories?: unknown;
  /** The timeline entries the check finds to send. */
  histories?: unknown;
};

const entry = (slug: string, over: Record<string, unknown> = {}) => ({
  slug, title: slug.toUpperCase(), template: "person", pending: 1,
  fields: ["history"], links: [], panel: false, properties: [], refused: [],
  conflict: null, blocked: [], uncommitted: false, settled: false, ...over,
});

const pullEntry = (slug: string, over: Record<string, unknown> = {}) => ({
  slug, title: slug.toUpperCase(), sections: ["History"], rows: [],
  metadata: [], blank: [], composed: [], uncommitted: [], ...over,
});

/** A backend that runs one job at a time, an article per poll. */
function backend(script: Script) {
  const asked: { url: string; body: unknown }[] = [];
  let held = Boolean(script.holdAt);
  let n = 0;
  let queue: string[] = [];
  let job: Record<string, unknown> = {
    id: "", kind: "", running: false, stopping: false, stopped: false,
    done: 0, total: 0, now: "", result: null, error: "", startedAt: "",
    finishedAt: "",
  };

  const empty = (kind: string, slugs: string[]) => ({
    check: {
      scope: "changed", considered: 0, tracked: script.slugs.length,
      changedLocally: script.slugs.length, entries: [], unreadable: [],
      uncreated: script.uncreated ?? [], categories: script.categories ?? null,
      histories: script.histories ?? null,
    },
    histories: { sent: [], failed: [] },
    look: { considered: 0, asked: slugs.length, entries: [], unreadable: [], coming: 0 },
    pull: { pulled: [], failed: [], quiet: [], verified: false },
    push: { pushed: [], failed: [], skipped: [], verified: false },
    create: { created: [], failed: [] },
  })[kind];

  /** One article, the way the backend's loop takes it. -> whether to stop. */
  function step(): boolean {
    const slug = queue[job.done as number];
    const r = job.result as Record<string, any>;
    const kind = job.kind as string;
    let dead = false;
    if (kind === "check") {
      const said = (script.planned?.(slug) ?? { entry: entry(slug) }) as Record<string, any>;
      if (said.unreadable) {
        r.unreadable.push(said.unreadable);
        dead = /could not be reached/.test(said.unreadable.reason);
      } else {
        r.entries.push(said.entry);
      }
      r.considered += 1;
    } else if (kind === "look") {
      const e = (script.pullPlanned?.(slug) ?? pullEntry(slug)) as Record<string, any>;
      r.entries.push(e);
      r.considered += 1;
      if (e.sections.length || e.rows.length || e.metadata.length) r.coming += 1;
    } else if (kind === "pull") {
      const said = (script.pulled?.(slug) ?? {
        row: { slug, pulled: ["History"], failed: [], kept: null, commit: null },
      }) as Record<string, any>;
      if (said.failed) r.failed.push(said.failed);
      else r.pulled.push(said.row);
      r.verified = r.pulled.length > 0 && !r.pulled.some((p: any) => p.failed.length);
    } else if (kind === "push") {
      const said = (script.pushed?.(slug) ?? {
        row: { slug, pushed: ["history"], failed: [], verified: true, commit: null },
      }) as Record<string, any>;
      if (said.failed) {
        r.failed.push(said.failed);
        dead = /could not be reached/.test(said.failed.reason);
      } else {
        r.pushed.push(said.row);
      }
      r.verified = r.pushed.length > 0 && r.pushed.every((p: any) => p.verified);
    } else if (kind === "histories") {
      const [book, key] = slug.split(":");
      r.sent.push({ book, key, heading: key });
    } else if (kind === "create") {
      r.created.push({ slug, wa_id: `new-${slug}`, state: "private" });
    }
    job.done = (job.done as number) + 1;
    return dead;
  }

  function advance() {
    if (!job.running) return;
    if (queue.length === 0) {
      job = { ...job, running: false, finishedAt: new Date().toISOString() };
      return;
    }
    if (job.stopping) {
      job = { ...job, running: false, stopping: false, stopped: true, now: "",
              finishedAt: new Date().toISOString() };
      return;
    }
    const slug = queue[job.done as number];
    if (held && slug === script.holdAt) {
      job = { ...job, now: slug.toUpperCase() };
      return;
    }
    const dead = step();
    const over = dead || (job.done as number) >= queue.length;
    job = {
      ...job,
      now: over ? "" : String(queue[job.done as number]).toUpperCase(),
      running: !over,
      finishedAt: over ? new Date().toISOString() : "",
      result: JSON.parse(JSON.stringify(job.result)),
    };
  }

  const answer = (body: unknown, status = 200) =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));

  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const method = init?.method ?? "GET";
    asked.push({ url: `${method} ${url}`, body });
    if (url === "/api/publish/job" && method === "POST") {
      const { kind, slugs, entries } = body as {
        kind: string; slugs?: string[]; entries?: { book: string; key: string }[];
      };
      if (job.running) {
        return answer({ detail: "A check is still going on the publish page" }, 409);
      }
      queue = kind === "check" ? script.slugs
        : kind === "histories" ? (entries ?? []).map((e) => `${e.book}:${e.key}`)
        : slugs ?? [];
      n += 1;
      job = {
        id: `${kind}-${n}`, kind, running: true, stopping: false,
        stopped: false, done: 0, total: queue.length,
        now: queue[0]?.toUpperCase() ?? "", result: empty(kind, queue),
        error: "", startedAt: new Date().toISOString(), finishedAt: "",
      };
      return answer(job);
    }
    if (url === "/api/publish/job") {
      advance();
      return answer(job);
    }
    if (url === "/api/publish/job/stop") {
      if (job.running) job = { ...job, stopping: true };
      return answer(job);
    }
    return answer({});
  });

  return {
    fetcher,
    asked,
    started: () => asked.filter((a) => a.url === "POST /api/publish/job"),
    release: () => {
      held = false;
    },
  };
}

/** The page, asking every few milliseconds rather than every 800. */
function page(onPushed = () => {}) {
  return render(<PublishAll onClose={() => {}} onPushed={onPushed} every={5} />);
}

async function serve(script: Script) {
  const served = backend(script);
  vi.stubGlobal("fetch", served.fetcher);
  return served;
}

beforeEach(() => {
  vi.stubGlobal("confirm", () => true);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // The page keeps its check in local storage, so one test's plan would
  // otherwise be the next one's starting point.
  window.localStorage.clear();
});

describe("reading many articles", () => {
  test("is one job on the backend, not a loop in the page", async () => {
    const { started } = await serve({ slugs: ["a", "b", "c", "d", "e", "f", "g"] });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/7 of 7 tracked articles read/)).toBeDefined());
    expect(started()).toHaveLength(1);
    expect(started()[0].body).toEqual({ kind: "check", onlyChanged: true });
  });

  test("checking everything is asked for as such", async () => {
    const { started } = await serve({ slugs: ["a"] });
    page();
    await userEvent.click(screen.getByRole("checkbox", { name: /check every tracked/ }));
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(started()).toHaveLength(1));
    expect(started()[0].body).toEqual({ kind: "check", onlyChanged: false });
  });

  test("counts them off and shows what it has found while reading the rest", async () => {
    const served = await serve({ slugs: ["a", "b", "c", "d", "e"], holdAt: "c" });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/Read 2 of 5 articles · reading C/)).toBeDefined());
    expect(screen.getByText("A")).toBeDefined();
    expect(screen.queryByText("E")).toBeNull();
    served.release();
    await waitFor(() => expect(screen.getByText("E")).toBeDefined());
  });

  test("stops reading when World Anvil stops answering, and says why", async () => {
    await serve({
      slugs: ["a", "b", "c", "d", "e", "f", "g", "h"],
      planned: (slug) => ({
        unreadable: {
          slug, title: slug,
          reason: "World Anvil could not be reached while reading the article.",
        },
      }),
    });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    // Said twice on purpose: once as the run's own error, once in the list of
    // what could not be read.
    await waitFor(() =>
      expect(screen.getAllByText(/could not be reached/).length).toBe(2));
    expect(screen.getByText(/1 of 8 tracked articles read/)).toBeDefined();
  });

  test("a category moved on World Anvil is said to have been followed", async () => {
    const onPushed = vi.fn();
    await serve({
      slugs: ["a"],
      categories: {
        renamed: [{ from: "People / Notable Persons / Sunhold - People",
                    to: "People / Sunhold - People" }],
        refiled: 3, commit: { committed: true, sha: "abc1234" }, error: "",
      },
    });
    page(onPushed);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(
      "Followed 1 category moved or renamed on World Anvil, refiling 3 articles " +
      "(abc1234): People / Notable Persons / Sunhold - People is now " +
      "People / Sunhold - People.")).toBeDefined());
    // The list beside the page is filed under the old paths until it reloads.
    await waitFor(() => expect(onPushed).toHaveBeenCalled());
  });

  test("and one it could not read them for says so", async () => {
    await serve({
      slugs: ["a"],
      categories: { renamed: [], refiled: 0, commit: null,
                    error: "World Anvil did not answer in time" },
    });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/categories could not be read again.*did not answer/))
        .toBeDefined());
  });

  test("says plainly when nothing needs sending", async () => {
    await serve({ slugs: [] });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/nothing to send/)).toBeDefined());
  });

  test("a job the backend refuses says why", async () => {
    const served = await serve({ slugs: ["a", "b"], holdAt: "a" });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "stop" })).toBeDefined());
    // A second press from another tab, say, while the first still runs.
    const second = await fetch("/api/publish/job", {
      method: "POST", body: JSON.stringify({ kind: "check" }),
    });
    expect(second.status).toBe(409);
    served.release();
  });
});

describe("leaving the page while it works", () => {
  test("a check still running is picked up where it has got to", async () => {
    await serve({ slugs: ["a", "b", "c", "d", "e"], holdAt: "c" });
    const first = page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read 2 of 5/)).toBeDefined());
    first.unmount();

    // Coming back: nothing is pressed, and the job is where it was.
    page();
    await waitFor(() => expect(screen.getByText(/Read 2 of 5/)).toBeDefined());
    expect(screen.getByText("B")).toBeDefined();
    expect(screen.getByRole("button", { name: "stop" })).toBeDefined();
    expect(screen.getByText(/other pages can be opened while it goes/)).toBeDefined();
  });

  test("one that finished while the page was closed is taken in on return", async () => {
    const served = await serve({ slugs: ["a", "b", "c"], holdAt: "b" });
    const first = page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read 1 of 3/)).toBeDefined());
    first.unmount();

    // It goes on without the page: asked from elsewhere until it ends.
    served.release();
    for (let i = 0; i < 5; i++) await fetch("/api/publish/job");

    page();
    await waitFor(() =>
      expect(screen.getByText(/3 of 3 tracked articles read/)).toBeDefined());
    expect(screen.getByRole("button", { name: /^Push 3 articles/ })).toBeDefined();
  });

  test("and only once: thrown away, it does not come back", async () => {
    await serve({ slugs: ["a", "b"] });
    const first = page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/2 of 2 tracked articles read/)).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "throw it away" }));
    first.unmount();

    page();
    // Give the arrival a moment to have happened.
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByText(/tracked articles read/)).toBeNull();
  });

  test("stopping asks the backend, and says where it stopped", async () => {
    const served = await serve({ slugs: ["a", "b", "c", "d"], holdAt: "c" });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read 2 of 4/)).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "stop" }));
    expect(served.asked.some((a) => a.url === "POST /api/publish/job/stop")).toBe(true);
    await waitFor(() => expect(screen.getByText(/Stopped after 2 of 4/)).toBeDefined());
    // What it had read is kept, and offered.
    expect(screen.getByRole("button", { name: /^Push 2 articles/ })).toBeDefined();
  });
});

describe("sending many articles", () => {
  async function checkedPage(script: Script) {
    const served = await serve(script);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read just now/)).toBeDefined());
    return served;
  }

  test("sends the chosen ones as one job and counts them off", async () => {
    const { started } = await checkedPage({ slugs: ["a", "b", "c", "d", "e"] });
    await userEvent.click(screen.getByRole("button", { name: /^Push 5 article/ }));
    await waitFor(() => expect(screen.getByText(/Pushed 5 articles/)).toBeDefined());
    const push = started().find((a) => (a.body as { kind: string }).kind === "push");
    expect((push!.body as { slugs: string[] }).slugs).toEqual(["a", "b", "c", "d", "e"]);
  });

  test("only the ticked ones", async () => {
    const { started } = await checkedPage({ slugs: ["a", "b", "c"] });
    await userEvent.click(screen.getByRole("checkbox", { name: /^B/ }));
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    await waitFor(() => expect(screen.getByText(/Pushed 2 articles/)).toBeDefined());
    const push = started().find((a) => (a.body as { kind: string }).kind === "push");
    expect((push!.body as { slugs: string[] }).slugs).toEqual(["a", "c"]);
  });

  test("asks before sending anything", async () => {
    const asked = vi.fn(() => false);
    vi.stubGlobal("confirm", asked);
    const { started } = await checkedPage({ slugs: ["a", "b"] });
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    expect(asked).toHaveBeenCalled();
    expect(started().some((a) => (a.body as { kind: string }).kind === "push")).toBe(false);
  });

  test("a run that sends nothing is not called verified", async () => {
    await checkedPage({
      slugs: ["a", "b", "c", "d"],
      pushed: (slug) => ({
        failed: { slug, reason: "World Anvil could not be reached while sending." },
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: /^Push 4 article/ }));
    await waitFor(() => expect(screen.getByText(/Nothing was pushed/)).toBeDefined());
    expect(screen.queryByText(/all verified/)).toBeNull();
  });

  test("a partial failure is reported alongside what did land", async () => {
    await checkedPage({
      slugs: ["a", "b"],
      pushed: (slug) => ({
        row: { slug, pushed: ["history"], failed: ["culture"], verified: false, commit: null },
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    await waitFor(() => expect(screen.getAllByText(/culture/).length).toBe(2));
    expect(screen.queryByText(/all verified/)).toBeNull();
  });

  test("a file already on World Anvil but not committed is offered too", async () => {
    // Moved from its own page: the site holds it, the manifest records it,
    // and git does not. It used to be listed as matching and left there.
    const { started } = await checkedPage({
      slugs: ["a", "b"],
      planned: (slug) => ({
        entry: entry(slug, slug === "a"
          ? { pending: 0, fields: [], uncommitted: true } : {}),
      }),
    });
    expect(screen.getByText(/pushing commits the file and sends nothing/)).toBeDefined();
    expect(screen.queryByText(/Already matching/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^Push 2 article/ }));
    await waitFor(() => expect(screen.getByText(/Pushed 2 articles/)).toBeDefined());
    const push = started().find((a) => (a.body as { kind: string }).kind === "push");
    expect((push!.body as { slugs: string[] }).slugs).toEqual(["a", "b"]);
  });

  test("but not one World Anvil has changed since", async () => {
    await checkedPage({
      slugs: ["a", "b"],
      planned: (slug) => ({
        entry: entry(slug, slug === "a"
          ? { pending: 0, fields: [], uncommitted: true,
              conflict: { cached: "2026-09-01", live: "2026-09-20" } } : {}),
      }),
    });
    expect(screen.getByRole("button", { name: /^Push 1 article/ })).toBeDefined();
    // It is listed as changed on World Anvil, and only there.
    expect(screen.getByText(/Changed on World Anvil since last read/)).toBeDefined();
    expect(screen.queryByText(/Already matching/)).toBeNull();
  });

  test("an article whose date alone moved is said to be taken as read", async () => {
    await checkedPage({
      slugs: ["a", "b"],
      planned: (slug) => ({
        entry: entry(slug, slug === "a"
          ? { pending: 0, fields: [], settled: true } : {}),
      }),
    });
    expect(screen.getByText(/taken\s+as read and not a conflict any more/)).toBeDefined();
    expect(screen.queryByText(/Changed on World Anvil since last read/)).toBeNull();
  });

  test("the list is refreshed once it has finished", async () => {
    const served = backend({ slugs: ["a"] });
    vi.stubGlobal("fetch", served.fetcher);
    const pushed = vi.fn();
    page(pushed);
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Push 1 article/ })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Push 1 article/ }));
    await waitFor(() => expect(screen.getByText(/Pushed 1 article/)).toBeDefined());
    expect(pushed).toHaveBeenCalled();
  });
});

describe("articles that are not on World Anvil yet", () => {
  const gravelmaw = [{ slug: "gravelmaw", title: "Gravelmaw", template: "species" }];

  test("are listed rather than left out", async () => {
    await serve({ slugs: ["a"], uncreated: gravelmaw });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText("Gravelmaw")).toBeDefined());
    expect(screen.getByText(/exists here and not on World Anvil/)).toBeDefined();
    expect(screen.getByRole("button", { name: /Create 1 on World Anvil/ })).toBeDefined();
  });

  test("all and none tick and untick every one of them", async () => {
    await serve({ slugs: ["a"], uncreated: [
      ...gravelmaw, { slug: "ossik", title: "Ossik", template: "species" }] });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText("Ossik")).toBeDefined());
    const box = screen.getByText(/exist here and not on World Anvil/).closest("div")!;
    await userEvent.click(within(box).getByRole("button", { name: "none" }));
    expect(within(box).getByRole("button", { name: "Create 0 on World Anvil" }))
      .toHaveProperty("disabled", true);
    await userEvent.click(within(box).getByRole("button", { name: "all" }));
    expect(within(box).getByRole("button", { name: "Create 2 on World Anvil" }))
      .toHaveProperty("disabled", false);
  });

  test("creating them is its own job, and asks first", async () => {
    const { started } = await serve({ slugs: [], uncreated: gravelmaw });
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText("Gravelmaw")).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /Create 1 on World Anvil/ }));
    await waitFor(() =>
      expect(started().map((a) => a.body)).toContainEqual(
        { kind: "create", slugs: ["gravelmaw"] }));
    expect(String(asked.mock.calls[0][0])).toMatch(/private and a Draft/);
    // Once made, it is no longer listed as missing.
    await waitFor(() => expect(screen.queryByText("Gravelmaw")).toBeNull());
  });

  test("still offered after a push, with no second check", async () => {
    await serve({ slugs: ["a"], uncreated: gravelmaw });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Push 1 article/ })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Push 1 article/ }));
    await waitFor(() => expect(screen.getByText(/Pushed 1 article/)).toBeDefined());
    expect(screen.getByRole("button", { name: /Create 1 on World Anvil/ })).toBeDefined();
  });

  test("send all pushes, then creates, on one question", async () => {
    const { started } = await serve({ slugs: ["a", "b"], uncreated: gravelmaw });
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Send all: push 2, create 1" }));
    await waitFor(() => expect(screen.queryByText("Gravelmaw")).toBeNull());
    expect(started().map((a) => a.body)).toEqual([
      { kind: "check", onlyChanged: true },
      { kind: "push", slugs: ["a", "b"] },
      { kind: "create", slugs: ["gravelmaw"] },
    ]);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(String(asked.mock.calls[0][0])).toMatch(/Push 2 articles and create 1 new one/);
  });

  test("send all sends the timeline entries last, on the same question", async () => {
    const histories = {
      entries: [
        { book: "ce", key: "0492-219", heading: "23 Octavo, CE 492", title: "The Joining",
          kind: "update", fields: ["content"] },
        { book: "ad", key: "4306", heading: "4306 AD", title: "The Fall",
          kind: "new", fields: [] },
      ],
      untitled: 0, unreadable: [],
    };
    const { started } = await serve({ slugs: ["a"], uncreated: gravelmaw, histories });
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Send all: push 1, create 1, timeline 2" }));
    await waitFor(() => expect(started()).toHaveLength(4));
    expect(started().map((a) => a.body)).toEqual([
      { kind: "check", onlyChanged: true },
      { kind: "push", slugs: ["a"] },
      { kind: "create", slugs: ["gravelmaw"] },
      { kind: "histories",
        entries: [{ book: "ce", key: "0492-219" }, { book: "ad", key: "4306" }] },
    ]);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(String(asked.mock.calls[0][0])).toMatch(
      /Push 1 article, create 1 new one and send 2 timeline entries/);
    expect(String(asked.mock.calls[0][0])).toMatch(/1 of the entries are new/);
  });

  test("send all is offered for timeline entries and one other kind", async () => {
    const histories = {
      entries: [{ book: "ce", key: "0492-219", heading: "23 Octavo, CE 492",
                  title: "The Joining", kind: "update", fields: ["content"] }],
      untitled: 0, unreadable: [],
    };
    const { started } = await serve({ slugs: ["a"], uncreated: [], histories });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Send all: push 1, timeline 1" }));
    await waitFor(() => expect(started()).toHaveLength(3));
    expect(started()[2].body).toEqual(
      { kind: "histories", entries: [{ book: "ce", key: "0492-219" }] });
  });

  test("send all is only offered when there is both to do", async () => {
    await serve({ slugs: ["a"], uncreated: [] });
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Push 1 article/ })).toBeDefined());
    expect(screen.queryByRole("button", { name: /^Send all/ })).toBeNull();
  });
});

describe("the other direction", () => {
  /**
   * A check works out what each file would send, so an article somebody
   * edited on the site reads as a conflict and nothing more. Knowing that
   * something differs is not knowing what differs, and the answer only
   * exists reading the other way round.
   */
  const conflicted = (slugs: string[], over: Partial<Script> = {}): Script => ({
    slugs,
    planned: (slug) => ({
      entry: entry(slug, {
        pending: 0, fields: [],
        conflict: { cached: "2026-09-01", live: "2026-09-20" },
      }),
    }),
    ...over,
  });

  async function checked(script: Script) {
    const served = await serve(script);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read just now/)).toBeDefined());
    return served;
  }

  const looked = (started: () => { body: unknown }[]) =>
    started().map((a) => a.body as { kind: string; slugs?: string[] })
      .filter((b) => b.kind === "look");

  test("a conflict offers to say what the site holds", async () => {
    await checked(conflicted(["a", "b"]));
    expect(screen.getByRole("button", { name: "See what's different" })).toBeDefined();
  });

  test("and asking names the fields, not just the articles", async () => {
    const { started } = await checked(conflicted(["a", "b"]));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByText(/World Anvil holds something newer on 2 articles/))
        .toBeDefined());
    // The whole point: the field name, and what kind of field it is.
    expect(screen.getAllByText(/History · the text of the section/).length).toBe(2);
    expect(looked(started)[0].slugs).toEqual(["a", "b"]);
  });

  test("only the conflicted articles are asked about", async () => {
    const { started } = await checked({
      slugs: ["a", "b", "c"],
      planned: (slug) => ({
        entry: entry(slug, {
          pending: 0, fields: [],
          conflict: slug === "b" ? { cached: "2026-09-01", live: "2026-09-20" } : null,
        }),
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() => expect(looked(started)[0]?.slugs).toEqual(["b"]));
  });

  test("one the file already matches is folded into a line that says why", async () => {
    await checked(conflicted(["a"], {
      pullPlanned: (slug) => pullEntry(slug, { sections: [] }),
    }));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() => expect(screen.getByText(/Nothing to bring back/)).toBeDefined());
    expect(screen.getByText(/1 other changed date on the site/)).toBeDefined();
    expect(screen.getByText(/moves the date without changing the text/)).toBeDefined();
    const panel = screen.getByText(/Nothing to bring back/).closest("div")!;
    expect(panel.querySelectorAll("input[type=checkbox]")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /^Write / })).toBeNull();
  });

  test("a field the site holds empty is named as kept, not pulled", async () => {
    await checked(conflicted(["a"], {
      pullPlanned: (slug) => pullEntry(slug, { blank: ["Culture"] }),
    }));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByText(/Empty on the site and kept here: Culture/)).toBeDefined());
  });

  test("pulling writes the chosen ones, as one job", async () => {
    const { started } = await checked(conflicted(["a", "b", "c"]));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Write 3 / })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Write 3 / }));
    await waitFor(() => expect(screen.getByText(/Pulled 3 articles/)).toBeDefined());
    expect(started().map((a) => a.body)).toContainEqual(
      { kind: "pull", slugs: ["a", "b", "c"] });
  });

  test("once written, nothing is left offering to write it again", async () => {
    await checked(conflicted(["a", "b"]));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Write 2 / }));
    await waitFor(() => expect(screen.getByText(/Pulled 2 articles/)).toBeDefined());
    expect(screen.queryByRole("button", { name: /^Write / })).toBeNull();
    expect(screen.queryByText(/World Anvil holds something newer/)).toBeNull();
    // Nor is either still called a conflict by the check above.
    expect(screen.queryByRole("button", { name: "See what's different" })).toBeNull();
    expect(screen.getByText(/Those are off the lists above/)).toBeDefined();
  });

  test("but one that failed stays, ticked, to be tried again", async () => {
    await checked(conflicted(["a", "b"], {
      pulled: (slug) => slug === "b"
        ? { failed: { slug, reason: "World Anvil answered 500" } }
        : { row: { slug, pulled: ["History"], failed: [], kept: null, commit: null } },
    }));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Write 2 / }));
    // The partial result shows "Pulled 1" while b is still going, so what is
    // waited for is the list as it stands once the job has finished.
    expect(await screen.findByRole("button", { name: /^Write 1 article/ })).toBeDefined();
    expect(screen.getByText(/Failed: b/)).toBeDefined();
    expect(screen.getByText(/World Anvil holds something newer on 1 article/)).toBeDefined();
  });

  test("and asks before writing over anything", async () => {
    const asked = vi.fn((_message?: string) => false);
    vi.stubGlobal("confirm", asked);
    const { started } = await checked(conflicted(["a"]));
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Write 1 / })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /^Write 1 / }));
    expect(String(asked.mock.calls[0][0])).toMatch(/over the local copy/);
    expect(started().some((a) => (a.body as { kind: string }).kind === "pull")).toBe(false);
  });
});

describe("what the panel leads with", () => {
  /**
   * Most conflicts have nothing behind them. Opening an article in the World
   * Anvil editor saves it, which moves the date without changing a word, so
   * the check calls it a conflict and a pull would bring back nothing.
   */
  const conflicted = (slug: string) => ({
    entry: entry(slug, {
      pending: 0, fields: [],
      conflict: { cached: "2026-09-01", live: "2026-09-20" },
    }),
  });

  async function looked(script: Script) {
    await serve(script);
    page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByText(/Read just now/)).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "See what's different" }));
  }

  test("the one with something, ahead of the ones without", async () => {
    await looked({
      slugs: ["a", "b", "c"],
      planned: conflicted,
      pullPlanned: (slug) => pullEntry(slug, {
        sections: [],
        metadata: slug === "b" ? [{ label: "icon", from: "ra-campfire", to: "ra-tree" }] : [],
      }),
    });
    // Once all three are read: the panel fills in as they arrive.
    await waitFor(() =>
      expect(screen.getByText(/2 others changed date on the site/)).toBeDefined());
    expect(screen.getByText(/holds something newer on 1 article/)).toBeDefined();
    expect(screen.getAllByRole("checkbox").filter(
      (c) => (c as HTMLInputElement).checked).length).toBe(1);
  });

  test("a property says what it is now and what it would become", async () => {
    await looked({
      slugs: ["a"],
      planned: conflicted,
      pullPlanned: (slug) => pullEntry(slug, {
        sections: [], metadata: [{ label: "icon", from: "ra-campfire", to: "ra-tree" }],
      }),
    });
    await waitFor(() =>
      expect(screen.getByText(/icon · ra-campfire → ra-tree/)).toBeDefined());
  });
});

describe("a check that outlives the page", () => {
  /**
   * A finished check is kept, with the moment it was taken, because a check
   * is only true until somebody edits something and nothing in the list would
   * show that it had gone stale.
   */
  async function checkedOnce() {
    await serve({ slugs: ["a", "b"] });
    const view = page();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() =>
      expect(screen.getByText(/2 of 2 tracked articles read/)).toBeDefined());
    return view;
  }

  test("comes back after the page is left and reopened", async () => {
    const view = await checkedOnce();
    view.unmount();
    // A backend with no memory of it — restarted, say. The page's own copy
    // is what brings it back.
    await serve({ slugs: ["a", "b"] });
    page();
    expect(screen.getByText(/2 of 2 tracked articles read/)).toBeDefined();
  });

  test("and says how old it is rather than passing for current", async () => {
    const view = await checkedOnce();
    view.unmount();
    await serve({ slugs: ["a", "b"] });
    page();
    expect(screen.getByText(/Read just now/)).toBeDefined();
    expect(screen.getByText(/edited since, here or on World Anvil, is not in this/))
      .toBeDefined();
  });

  test("throwing it away leaves nothing behind", async () => {
    const view = await checkedOnce();
    view.unmount();
    await serve({ slugs: ["a", "b"] });
    page();
    await userEvent.click(screen.getByRole("button", { name: "throw it away" }));
    expect(screen.queryByText(/tracked articles read/)).toBeNull();
    const kept = window.localStorage.getItem("meridia.publishCheck");
    expect(kept === null || !JSON.parse(kept).plan).toBe(true);
  });

  test("nothing is kept before a check has ever run", async () => {
    await serve({ slugs: ["a"] });
    page();
    await new Promise((r) => setTimeout(r, 20));
    expect(window.localStorage.getItem("meridia.publishCheck")).toBeNull();
    expect(screen.queryByText(/Read /)).toBeNull();
  });

  test("a stored value of the wrong shape is ignored, not rendered", async () => {
    window.localStorage.setItem("meridia.publishCheck", '["not", "a", "check"]');
    await serve({ slugs: ["a"] });
    page();
    expect(screen.queryByText(/tracked articles read/)).toBeNull();
  });
});

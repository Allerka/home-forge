import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Publish from "./Publish";

/**
 * One article's publishing panel: what it counts as pending, what it refuses
 * to count, and the two ways out of a conflict.
 *
 * The counting is where this has gone wrong twice. A property the file changed
 * — an icon, then a category — was left out of the total, so the panel said
 * there was nothing to send for something a push would have written.
 */

type Plan = Record<string, unknown>;

const matching: Plan = {
  slug: "norland",
  tracked: true,
  wa_id: "id",
  url: "https://example.invalid/a/norland",
  state: "public",
  changed: [],
  unchanged: 19,
  conflict: null,
  sidebarLinks: [],
  sidebarUnknown: [],
  sidebarPanel: null,
  sidebarWarnings: [],
  metadata: [],
};

function answering(plan: Plan, pushed: Plan = {}) {
  const asked: string[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    asked.push(`${init?.method ?? "GET"} ${url}`);
    const body = (init?.method ?? "GET") === "GET" ? plan : { ...plan, ...pushed };
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
  return { fetcher, asked };
}

async function checked(plan: Plan, pushed: Plan = {}) {
  const served = answering(plan, pushed);
  vi.stubGlobal("fetch", served.fetcher);
  const onPushed = vi.fn();
  render(<Publish slug="norland" title="Norland" onPushed={onPushed} />);
  await userEvent.click(screen.getByRole("button", { name: "Check what I'd send" }));
  return { ...served, onPushed };
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what counts as something to send", () => {
  test("a differing field does", async () => {
    await checked({ ...matching, changed: [{ key: "history", local: 9, remote: 4 }] });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push 1 change/ })).toBeDefined(),
    );
  });

  test("so does a sidebar link that has moved", async () => {
    await checked({
      ...matching,
      sidebarLinks: [{
        label: "Leader", key: "leader", value: "Aldwin VIII", wants: "Person",
        multi: false, target: { id: "x", title: "Aldwin VIII" }, differs: true,
      }],
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push 1 change/ })).toBeDefined(),
    );
  });

  test("so does the article's own icon — the miss that started this", async () => {
    await checked({
      ...matching,
      metadata: [{ key: "icon", label: "icon", local: "ra ra-crown", live: "" }],
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push 1 change/ })).toBeDefined(),
    );
    expect(screen.getByText(/icon would change/)).toBeDefined();
  });

  test("a property World Anvil cannot take does not", async () => {
    await checked({
      ...matching,
      metadata: [{
        key: "category", label: "category", local: "Nowhere",
        live: "Locations", problem: "World Anvil has no category at 'Nowhere'",
      }],
    });
    await waitFor(() =>
      expect(screen.getByText(/no category at 'Nowhere'/)).toBeDefined(),
    );
    expect(screen.queryByRole("button", { name: /Push \d+ change/ })).toBeNull();
  });

  test("a panel the author wrote by hand does not", async () => {
    await checked({
      ...matching,
      sidebarPanel: {
        key: "sidepanelcontenttop", text: "[b]Population:[/b] 8m", rows: ["Population"],
        live: "something a person wrote", differs: true, safe: false,
      },
    });
    await waitFor(() => expect(screen.getByText(/Not sent/)).toBeDefined());
    expect(screen.queryByRole("button", { name: /Push \d+ change/ })).toBeNull();
  });

  test("nothing differing offers no button at all", async () => {
    await checked(matching);
    await waitFor(() =>
      expect(screen.getByText(/Every field matches the live article/)).toBeDefined(),
    );
    expect(screen.queryByRole("button", { name: /Push \d+ change/ })).toBeNull();
  });

  test("a check that settles the manifest tells the page to refresh", async () => {
    const { onPushed } = await checked({ ...matching, recorded: true });
    await waitFor(() => expect(onPushed).toHaveBeenCalled());
  });

  test("and one that changes nothing does not", async () => {
    const { onPushed } = await checked({ ...matching, recorded: false });
    await waitFor(() =>
      expect(screen.getByText(/Every field matches/)).toBeDefined(),
    );
    expect(onPushed).not.toHaveBeenCalled();
  });
});

describe("an article that moved on the site", () => {
  const conflicted = {
    ...matching,
    changed: [{ key: "history", local: 9, remote: 4 }],
    conflict: { cached: "yesterday", live: "today" },
  };

  test("is refused, with both timestamps shown", async () => {
    await checked(conflicted);
    await waitFor(() =>
      expect(screen.getByText(/Changed on World Anvil since this copy was read/))
        .toBeDefined(),
    );
    expect(screen.getByText(/yesterday/)).toBeDefined();
    expect(screen.queryByRole("button", { name: /^Push \d+ change/ })).toBeNull();
  });

  test("offers both ways out: overwrite it, or take its version", async () => {
    await checked(conflicted);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push anyway/ })).toBeDefined(),
    );
    expect(
      screen.getByRole("button", { name: /Pull the site's version instead/ }),
    ).toBeDefined();
  });

  test("overwriting asks first and says where the old copy went", async () => {
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { asked: calls } = await checked(conflicted, {
      pushed: ["history"], verified: true, forced: true,
      keptCopy: "companion_app/schemas/overwritten/x.json",
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push anyway/ })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: /Push anyway/ }));

    expect(String(asked.mock.calls[0][0])).toMatch(/overwritten/);
    await waitFor(() =>
      expect(screen.getByText(/schemas\/overwritten/)).toBeDefined(),
    );
    expect(calls.some((c) => c.includes("force=true"))).toBe(true);
  });

  test("declining the question sends nothing", async () => {
    vi.stubGlobal("confirm", () => false);
    const { asked } = await checked(conflicted);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Push anyway/ })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: /Push anyway/ }));
    expect(asked.some((c) => c.startsWith("POST"))).toBe(false);
  });
});

describe("an entity with no article yet", () => {
  test("is offered a create rather than a push", async () => {
    await checked({
      slug: "gravelmaw", tracked: false,
      reason: "no wa_id; this entity is not on World Anvil yet",
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create on World Anvil" }))
        .toBeDefined(),
    );
    expect(screen.getByText(/not on World Anvil yet/)).toBeDefined();
  });
});

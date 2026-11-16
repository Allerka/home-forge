import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";

/**
 * What the editor says about itself when something is wrong with it.
 *
 * Both of these were found by the author rather than by anything here: a page
 * left open while the servers were down said "Nothing matches that filter",
 * and a backend running code older than the files on disk said nothing at all
 * until a create returned a 500.
 */

function entity(title: string, extra: Record<string, unknown> = {}) {
  return {
    slug: title.toLowerCase(),
    path: `meridia/nations/${title}/canon.md`,
    title,
    template: "organization",
    status: "canon",
    wa_id: "id-" + title,
    wa_state: "public",
    icon: "",
    folder: "meridia/nations",
    category: "Locations / Nations",
    words: 100,
    dirty: false,
    uncommitted: false,
    ...extra,
  };
}

/** A backend that answers, until it is told to stop. */
function backend(
  options: { stale?: boolean; offline?: boolean; entities?: unknown[];
             fields?: unknown[]; aside?: string[]; template?: string } = {},
) {
  const norland = entity("Norland", options.template ? { template: options.template } : {});
  const state = {
    up: true, stale: options.stale ?? false, working: [] as unknown[],
  };
  const fetcher = vi.fn((url: string) => {
    if (!state.up) return Promise.reject(new TypeError("Failed to fetch"));
    const ok = (body: unknown) =>
      Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
    if (url.startsWith("/api/health")) {
      return ok({
        ok: true, templates: 26, stale: state.stale, working: state.working,
        offline: options.offline ?? false,
        lastJob: { id: "", kind: "", finishedAt: "" },
      });
    }
    if (url === "/api/entities") {
      return ok({
        entities: options.entities ?? [norland],
        folders: ["meridia/nations"],
        templates: ["organization"],
      });
    }
    // Enough of one article for the view to render: the shapes each panel
    // reads, nothing more.
    // A save answers with the whole article, the way the backend does.
    if (url === "/api/entities/norland" || url === "/api/entities/norland/frontmatter" ||
        url === "/api/entities/norland/sidebar") {
      const { dirty: _dirty, uncommitted: _held, ...rest } = norland;
      return ok({
        entity: rest,
        fields: options.fields ??
          [{ label: "History", key: "history", section: "Body", value: "" }],
        aside: options.aside,
        sidebar: [],
        frontmatter: { entity: "norland", era: "post-fall", status: "canon" },
      });
    }
    if (url === "/api/entities/norland/live") {
      return ok({
        slug: "norland", tracked: true, wa_id: "id-Norland", state: "public",
        icon: { slug: "norland", tracked: true, local: "", live: "", differs: false },
        category: { slug: "norland", tracked: true, local: "Locations / Nations",
                    live: "Locations / Nations", differs: false, problem: null },
        images: [], slots: [], relatives: [],
      });
    }
    if (url.startsWith("/api/lineage")) {
      return ok({ read: null, children: [], coParents: [] });
    }
    if (url === "/api/categories") {
      return ok({
        categories: [{ id: "1", title: "Nations", path: "Locations / Nations",
                       articles: 1 }],
        eras: ["post-fall"], statuses: ["canon"], editable: [],
      });
    }
    if (url.includes("/sidebar")) return ok({ template: "organization", labels: [] });
    if (url === "/icons/icons.json") return ok([]);
    return ok({});
  });
  return { fetcher, state };
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // The address is the screen, and jsdom keeps it between tests: one that
  // opens the publish page would start the next one there.
  window.history.replaceState(null, "", "/");
});

describe("when the backend is not there", () => {
  test("says so, rather than showing an empty list", async () => {
    const { fetcher, state } = backend();
    state.up = false;
    vi.stubGlobal("fetch", fetcher);
    render(<App />);

    await waitFor(() =>
      expect(screen.getByText(/cannot reach its backend/)).toBeDefined(),
    );
    expect(screen.getByText(/could not be read/)).toBeDefined();
    expect(screen.queryByText(/Nothing matches that filter/)).toBeNull();
  });

  test("names the command that starts it", async () => {
    const { fetcher, state } = backend();
    state.up = false;
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/start\.bat/)).toBeDefined(),
    );
  });

  test("picks up again when asked, without a reload", async () => {
    const { fetcher, state } = backend();
    state.up = false;
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/cannot reach its backend/)).toBeDefined(),
    );

    state.up = true;
    await userEvent.click(screen.getByRole("button", { name: "Try now" }));
    await waitFor(() =>
      expect(screen.queryByText(/cannot reach its backend/)).toBeNull(),
    );
    expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined();
  });

  test("an empty corpus still reads as empty, not as unreachable", async () => {
    const { fetcher } = backend({ entities: [] });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/Nothing matches that filter/)).toBeDefined(),
    );
    expect(screen.queryByText(/cannot reach its backend/)).toBeNull();
  });
});

describe("the page buttons", () => {
  /**
   * The buttons that open another page sit above the search, apart from the
   * two that only change what the list shows, and say which page is open.
   */
  test("are their own row, and mark the page that is open", async () => {
    const { fetcher } = backend();
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    const pages = screen.getByRole("navigation", { name: "Pages" });
    expect(within(pages).getAllByRole("button").map((b) => b.textContent)).toEqual(
      ["Publish", "Sync", "Dates", "World", "Categories", "Maps", "Boards", "Pictures", "To do", "New"]);
    expect(within(pages).queryByRole("button", { name: /By category|Search text/ })).toBeNull();
    // Ahead of the search box in the page's order.
    const search = screen.getByPlaceholderText(/Filter by name/);
    expect(pages.compareDocumentPosition(search) & Node.DOCUMENT_POSITION_FOLLOWING)
      .toBeTruthy();

    expect(within(pages).queryByRole("button", { current: "page" })).toBeNull();
    await userEvent.click(within(pages).getByRole("button", { name: "Categories" }));
    expect(within(pages).getByRole("button", { current: "page" }).textContent).toBe("Categories");
  });
});

describe("when the backend is running older code", () => {
  test("says so, and what to do about it", async () => {
    const { fetcher } = backend({ stale: true });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/running older code than the files on disk/))
        .toBeDefined(),
    );
    expect(screen.getByText(/does not reload itself/)).toBeDefined();
  });

  test("and says nothing when it is current", async () => {
    const { fetcher } = backend({ stale: false });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined(),
    );
    expect(screen.queryByText(/running older code/)).toBeNull();
  });
});

describe("when the backend is in offline mode", () => {
  test("says that World Anvil is out of reach from this copy", async () => {
    const { fetcher } = backend({ offline: true });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() => expect(screen.getByText(/Offline mode\./)).toBeDefined());
    expect(screen.getByText(/does not contact World Anvil/)).toBeDefined();
    // The files still load: offline mode is about the site, not the backend.
    expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined();
    expect(screen.queryByText(/cannot reach its backend/)).toBeNull();
    // Offline is the only place work is left for a person to commit.
    expect(screen.getByRole("button", { name: /Commit changes/ })).toBeDefined();
  });

  test("and says nothing on the server, where publishing commits", async () => {
    const { fetcher } = backend({ offline: false });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined(),
    );
    expect(screen.queryByText(/Offline mode\./)).toBeNull();
    expect(screen.queryByRole("button", { name: /Commit changes/ })).toBeNull();
  });
});

describe("what React is told about the article view", () => {
  test("nothing, which is the point", async () => {
    // Two siblings carried the same key for a while — the parents panel and
    // the sidebar were both keyed by the slug — and React uses keys to tell
    // siblings apart across renders. It said so in a console nobody reads,
    // so it is said here instead.
    const complaints: unknown[][] = [];
    const wasError = console.error;
    const wasWarn = console.warn;
    console.error = (...args: unknown[]) => complaints.push(args);
    console.warn = (...args: unknown[]) => complaints.push(args);
    try {
      const { fetcher } = backend();
      vi.stubGlobal("fetch", fetcher);
      render(<App />);
      await waitFor(() =>
        expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined());
      await userEvent.click(screen.getByRole("button", { name: /Norland/ }));
      await waitFor(() => expect(screen.getByText(/Frontmatter/i)).toBeDefined());
    } finally {
      console.error = wasError;
      console.warn = wasWarn;
    }
    const keys = complaints.filter((c) => /same key/i.test(String(c[0])));
    expect(keys.map((c) => String(c[0]).slice(0, 80))).toEqual([]);
  });
});

describe("parents and spouses", () => {
  async function open(template: string) {
    const { fetcher } = backend({ template });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: /Norland/ }));
    await waitFor(() => expect(screen.getByText(/Frontmatter/i)).toBeDefined());
  }

  test("are offered on a person", async () => {
    await open("person");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /add a parent or a spouse/ })).toBeDefined());
  });

  test("are not offered on anything else", async () => {
    await open("organization");
    expect(screen.queryByRole("button", { name: /add a parent or a spouse/ })).toBeNull();
  });
});

describe("the marks against an article", () => {
  test("amber for differing from the last push", async () => {
    const { fetcher } = backend({ entities: [entity("Norland", { dirty: true })] });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByTitle(/differs from the last recorded push/))
        .toBeDefined(),
    );
  });

  test("hollow for work git has no copy of", async () => {
    const { fetcher } = backend({
      entities: [entity("Norland", { uncommitted: true })],
    });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByTitle(/changed since the last commit/)).toBeDefined(),
    );
  });

  test("both at once, being different kinds of unfinished", async () => {
    const { fetcher } = backend({
      entities: [entity("Norland", { dirty: true, uncommitted: true })],
    });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByTitle(/differs from the last recorded push/))
        .toBeDefined(),
    );
    expect(screen.getByTitle(/changed since the last commit/)).toBeDefined();
  });

  test("and neither when there is nothing to say", async () => {
    const { fetcher } = backend();
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined(),
    );
    expect(screen.queryByTitle(/differs from the last recorded push/)).toBeNull();
    expect(screen.queryByTitle(/changed since the last commit/)).toBeNull();
  });
});

describe("the icon beside each title", () => {
  test("is drawn as World Anvil has it, at the size of the line", async () => {
    const { fetcher } = backend({
      entities: [entity("Norland", { icon: "ra ra-3x ra-castle-flag" })],
    });
    vi.stubGlobal("fetch", fetcher);
    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByTitle("ra ra-3x ra-castle-flag")).toBeDefined());
    const drawn = container.querySelector("nav i, aside i, button i");
    expect(drawn?.className).toContain("ra ra-castle-flag");
    expect(drawn?.className).not.toContain("ra-3x");
  });

  test("and one with none shows a ring, so it stands out", async () => {
    const { fetcher } = backend({ entities: [entity("Norland", { icon: "" })] });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() => expect(screen.getByTitle("no icon yet")).toBeDefined());
    expect(screen.getByLabelText("no icon")).toBeDefined();
  });
});

describe("work still going on the backend", () => {
  /**
   * A check, a push or a pull runs on the backend now, so it carries on when
   * its page is left. Leaving it used to leave no sign that anything was
   * still happening, or that it had finished with something to show.
   */
  const pushing = {
    what: "publish", kind: "push", done: 3, total: 10, now: "Norland",
    stopping: false,
  };

  test("is shown on another screen, with where it has got to", async () => {
    const { fetcher, state } = backend();
    state.working = [pushing];
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() => expect(screen.getByText("Pushing")).toBeDefined());
    expect(screen.getByText(/3 of 10 · Norland/)).toBeDefined();
    expect(screen.getByRole("button", { name: "open Publish" })).toBeDefined();
  });

  test("and opens the page it belongs to", async () => {
    const { fetcher, state } = backend();
    state.working = [pushing];
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "open Publish" })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "open Publish" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Publish" })).toBeDefined());
  });

  test("says so when it ends while its page is closed", async () => {
    const { fetcher, state } = backend();
    state.working = [pushing];
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() => expect(screen.getByText("Pushing")).toBeDefined());
    state.working = [];
    await waitFor(() =>
      expect(screen.getByText("The push has finished.")).toBeDefined(),
      { timeout: 5000 });
    expect(screen.getByRole("button", { name: "see what it found" })).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "dismiss" }));
    expect(screen.queryByText("The push has finished.")).toBeNull();
  });

  test("and nothing is shown when nothing is running", async () => {
    const { fetcher } = backend();
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Norland/ })).toBeDefined());
    expect(screen.queryByText(/open Publish|open Pictures/)).toBeNull();
  });
});

describe("unsaved work and the other screens", () => {
  /**
   * The sidebar and the frontmatter keep their unsaved rows themselves, and
   * opening the publish screen took the editor off the page, so the rows went
   * with it and nothing said so. The editor is kept behind the other screens.
   */
  async function editedThenPublish() {
    const { fetcher } = backend();
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Norland/ }));
    await userEvent.click(await screen.findByRole("button", { name: "add nations" }));
    await userEvent.type(screen.getByPlaceholderText("[norland, eastmarch]"), "eastmarch");
    expect(screen.getByRole("button", { name: "Save frontmatter" })).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Publish" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Publish" })).toBeDefined());
  }

  test("opening the publish screen keeps what was not saved", async () => {
    await editedThenPublish();
    await userEvent.click(screen.getByRole("button", { name: "back to the editor" }));
    expect(screen.getByRole("button", { name: "Save frontmatter" })).toBeDefined();
    expect((screen.getByPlaceholderText("[norland, eastmarch]") as HTMLInputElement).value)
      .toBe("eastmarch");
  });

  test("and the publish screen says it is there, and not sent", async () => {
    await editedThenPublish();
    expect(screen.getByText(/Norland has unsaved changes/)).toBeDefined();
    expect(screen.getByText(/nothing unsaved is sent by a push/)).toBeDefined();
  });

  test("going to another screen asks nothing, since nothing is lost", async () => {
    const asked = vi.fn(() => true);
    vi.stubGlobal("confirm", asked);
    await editedThenPublish();
    expect(asked).not.toHaveBeenCalled();
  });
});

describe("the Save button saves everything it counts", () => {
  /**
   * The button counted the frontmatter's and the sidebar's unsaved values
   * and saved only the text fields, so "Save 1" on a frontmatter change sent
   * nothing and the change stayed unsaved.
   */
  async function nationsTyped() {
    const { fetcher } = backend();
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Norland/ }));
    await userEvent.click(await screen.findByRole("button", { name: "add nations" }));
    await userEvent.type(screen.getByPlaceholderText("[norland, eastmarch]"), "eastmarch");
    return fetcher;
  }

  const frontmatterSaves = (fetcher: ReturnType<typeof vi.fn>) =>
    fetcher.mock.calls.filter(([url, init]) =>
      String(url).endsWith("/frontmatter") && (init as RequestInit | undefined)?.method === "PUT");

  test("a frontmatter change alone is saved by the page's Save", async () => {
    const fetcher = await nationsTyped();
    await userEvent.click(screen.getByRole("button", { name: "Save 1" }));
    await waitFor(() => expect(frontmatterSaves(fetcher)).toHaveLength(1));
    expect(JSON.parse(String((frontmatterSaves(fetcher)[0][1] as RequestInit).body)))
      .toEqual({ values: { nations: "eastmarch" } });
  });

  test("and by Ctrl+S", async () => {
    const fetcher = await nationsTyped();
    await userEvent.keyboard("{Control>}s{/Control}");
    await waitFor(() => expect(frontmatterSaves(fetcher)).toHaveLength(1));
  });
});

describe("fields this kind of article sets aside", () => {
  const field = (label: string, value = "") =>
    ({ label, key: label.toLowerCase(), section: "body", value, hint: "" });

  async function opened() {
    // Every empty field is wanted on screen, so only the setting aside hides one.
    window.localStorage.setItem("meridia.onlyFilled", "false");
    const { fetcher } = backend({
      fields: [field("History"), field("Worship"), field("Mythology", "The first light.")],
      aside: ["Worship", "Mythology"],
    });
    vi.stubGlobal("fetch", fetcher);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Norland/ }));
    await screen.findByRole("heading", { name: "History" });
  }

  afterEach(() => window.localStorage.clear());

  test("stay out of the list while empty, and show once they hold text", async () => {
    await opened();
    expect(screen.queryByRole("heading", { name: "Worship" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Mythology" })).toBeDefined();
  });

  test("come back when every field is asked for, and it is remembered", async () => {
    await opened();
    await userEvent.click(screen.getByLabelText("Every field"));
    expect(screen.getByRole("heading", { name: "Worship" })).toBeDefined();
    expect(window.localStorage.getItem("meridia.everyField")).toBe("true");
  });
});

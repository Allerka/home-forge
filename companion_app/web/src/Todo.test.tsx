import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Todo from "./Todo";

/**
 * What is left to write, counted from the files on every load.
 *
 * Nothing here is kept by hand, which is the whole point of it: a checklist in
 * a file drifts out of step with the corpus, and this corpus has drifted that
 * way before. So the figures come from the same read as the rows, and a section
 * with nothing in it says so rather than showing an empty list.
 */

function tasks(over: Record<string, unknown> = {}) {
  return {
    counts: {
      entities: 144, decisions: 1, missing: 1, uncompiled: 1,
      gaps: 1, thin: 1, empty: 2,
    },
    notesPath: "meridia/_working/open-questions.md",
    notes: [{ heading: "The Five Elements", gist: "no reference file yet" }],
    decisions: [
      {
        slug: "norland", title: "Norland",
        rows: [
          { label: "Leader", value: "Aldwin VIII", why: "names no article" },
        ],
      },
    ],
    missing: [{ title: "Sun-Warden", wanted_by: ["Westerra", "Shen-Dao"] }],
    uncompiled: [
      { slug: "southmere", title: "Southmere", template: "organization", folder: "meridia/nations", words: 3000 },
    ],
    gaps: [
      {
        slug: "eastmarch", title: "Eastmarch", template: "organization",
        folder: "meridia/nations", words: 2000, fields: ["laws", "education"],
      },
    ],
    thin: [
      { slug: "gravelmaw", title: "Gravelmaw", template: "species", folder: "starverse", words: 40 },
    ],
    empty: [
      { slug: "marchish", title: "Marchish", template: "language", folder: "meridia/languages", words: 0 },
      { slug: "merish", title: "Merish", template: "language", folder: "meridia/languages", words: 0 },
    ],
    ...over,
  };
}

const NO_DRIFT = { differ: [], age: 120, refreshed: null };

function mounted(
  payload: Record<string, unknown> = tasks(),
  drift: Record<string, unknown> = NO_DRIFT,
) {
  const fetcher = vi.fn((url: string, _init?: RequestInit) =>
    Promise.resolve(
      new Response(JSON.stringify(String(url).includes("/api/titles") ? drift : payload),
        { status: 200 }),
    ),
  );
  vi.stubGlobal("fetch", fetcher);
  const onOpen = vi.fn();
  render(<Todo onOpen={onOpen} onClose={() => {}} />);
  return { fetcher, onOpen };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the page as a whole", () => {
  test("says what it counted, and that it was counted", async () => {
    mounted();
    await waitFor(() =>
      expect(screen.getByText(/Counted from 144 entities on load/)).toBeDefined(),
    );
    expect(screen.getByText(/nothing here is kept by hand/)).toBeDefined();
  });

  test("opens on the rows that need a decision rather than prose", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    expect(screen.getByText(/names no article/)).toBeDefined();
    // The others are closed until asked for.
    expect(screen.queryByText("Southmere")).toBeNull();
  });

  test("the open questions file is quoted, and named", async () => {
    mounted();
    await waitFor(() =>
      expect(screen.getByText(/meridia\/_working\/open-questions.md/)).toBeDefined(),
    );
    expect(screen.getByText("The Five Elements")).toBeDefined();
  });

  test("and stays when there are none, so the first entry can be added", async () => {
    mounted(tasks({ notes: [] }));
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    expect(screen.getByText(/open-questions/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Done" })).toBeNull();
    expect(screen.getByLabelText("New entry")).toBeDefined();
  });
});

describe("the sections", () => {
  test("open one at a time", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Prose not yet in template fields"));
    expect(screen.getByText("Southmere")).toBeDefined();
    expect(screen.queryByText("Norland")).toBeNull();
  });

  test("close again when pressed twice", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Rows waiting on a decision"));
    expect(screen.queryByText("Norland")).toBeNull();
  });

  test("carry their count whether open or shut", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Empty articles")).toBeDefined());
    expect(screen.getByText("2")).toBeDefined();
  });

  test("an empty one says so rather than showing a blank list", async () => {
    mounted(
      tasks({
        thin: [],
        counts: { ...tasks().counts, thin: 0 },
      }),
    );
    await waitFor(() => expect(screen.getByText("Started, under 100 words")).toBeDefined());
    await userEvent.click(screen.getByText("Started, under 100 words"));
    expect(screen.getByText("Nothing here.")).toBeDefined();
  });

  test("each explains what it is asking for", async () => {
    mounted();
    await waitFor(() =>
      expect(screen.getByText(/Each needs a call rather than prose/)).toBeDefined(),
    );
    await userEvent.click(screen.getByText("Written articles with empty fields"));
    expect(screen.getByText(/fields that stay empty on purpose/)).toBeDefined();
  });
});

describe("what the rows carry", () => {
  test("an article opens from its name", async () => {
    const { onOpen } = mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Norland"));
    expect(onOpen).toHaveBeenCalledWith("norland");
  });

  test("a missing article names what wanted it, and cannot be opened", async () => {
    const { onOpen } = mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Articles something points at"));
    expect(screen.getByText(/wanted by Westerra, Shen-Dao/)).toBeDefined();
    await userEvent.click(screen.getByText("Sun-Warden"));
    expect(onOpen).not.toHaveBeenCalled();
  });

  test("a gap counts its empty fields", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Written articles with empty fields"));
    expect(screen.getByText(/2 empty · 2000 words/)).toBeDefined();
  });

  test("empty articles are grouped by folder and counted per folder", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    await userEvent.click(screen.getByText("Empty articles"));
    expect(screen.getByText("meridia/languages (2)")).toBeDefined();
    expect(screen.getByText("Marchish")).toBeDefined();
    expect(screen.getByText("Merish")).toBeDefined();
  });
});

describe("before and instead of the figures", () => {
  test("says it is reading rather than showing zeroes", () => {
    vi.stubGlobal("fetch", () => new Promise(() => {}));
    render(<Todo onOpen={() => {}} onClose={() => {}} />);
    expect(screen.getByText("Reading the corpus…")).toBeDefined();
  });

  test("a backend that is not there is said in words", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    render(<Todo onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByText("The editor cannot reach its backend.")).toBeDefined(),
    );
  });
});

describe("titles that differ from World Anvil", () => {
  const drift = {
    differ: [
      { slug: "shen-dao", wa_id: "a", file: "Shen-Dao", site: "Shen'Da-o" },
    ],
    age: 180,
    refreshed: null,
  };

  test("lists the file's title beside the site's, and how old the reading is", async () => {
    mounted(tasks(), drift);
    await waitFor(() => expect(screen.getByText(/1 title differ from World Anvil/)).toBeDefined());
    expect(screen.getByText("Shen-Dao")).toBeDefined();
    expect(screen.getByText(/site: Shen'Da-o/)).toBeDefined();
    expect(screen.getByText(/read 3 min ago/)).toBeDefined();
  });

  test("says nothing when every title agrees", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    expect(screen.queryByText(/differ from World Anvil/)).toBeNull();
  });

  test("choosing the file's title posts the choice, then reads the list again", async () => {
    const { fetcher } = mounted(tasks(), drift);
    await waitFor(() => expect(screen.getByText("Use the file's")).toBeDefined());
    await userEvent.setup().click(screen.getByText("Use the file's"));
    await waitFor(() => {
      const posted = fetcher.mock.calls.find(
        ([url, init]) => String(url).endsWith("/api/entities/shen-dao/title")
          && (init as RequestInit | undefined)?.method === "POST");
      expect(posted).toBeDefined();
      expect(JSON.parse(String((posted![1] as RequestInit).body))).toEqual({ side: "file" });
    });
  });
});

describe("the working notes", () => {
  function withNotes() {
    const sent: { url: string; init?: RequestInit }[] = [];
    let notes = [{ heading: "The Five Elements", gist: "no reference file yet" }];
    const fetcher = vi.fn((url: string, init?: RequestInit) => {
      if (url.startsWith("/api/todo/notes")) {
        sent.push({ url, init });
        notes = init?.method === "DELETE"
          ? []
          : [...notes, { heading: "Rename Haverly", gist: "the older one" }];
        return Promise.resolve(new Response(JSON.stringify({ notes })));
      }
      return Promise.resolve(new Response(JSON.stringify(
        url.includes("/api/titles") ? NO_DRIFT : tasks())));
    });
    vi.stubGlobal("fetch", fetcher);
    render(<Todo onOpen={() => {}} onClose={() => {}} />);
    return sent;
  }

  test("an entry is added with a heading and details", async () => {
    const sent = withNotes();
    await screen.findByText("The Five Elements");
    await userEvent.type(screen.getByLabelText("New entry"), "Rename Haverly");
    await userEvent.type(screen.getByLabelText("Details"), "the older one");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Rename Haverly")).toBeTruthy();
    expect(JSON.parse(String(sent[0].init?.body)))
      .toEqual({ heading: "Rename Haverly", text: "the older one" });
    expect((screen.getByLabelText("New entry") as HTMLInputElement).value).toBe("");
  });

  test("an entry marked done leaves the list", async () => {
    const sent = withNotes();
    await screen.findByText("The Five Elements");
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("The Five Elements")).toBeNull());
    expect(sent[0].url).toBe("/api/todo/notes?heading=The%20Five%20Elements");
    expect(sent[0].init?.method).toBe("DELETE");
  });

  test("Add waits for a heading", async () => {
    withNotes();
    await screen.findByText("The Five Elements");
    expect((screen.getByRole("button", { name: "Add" }) as HTMLButtonElement).disabled)
      .toBe(true);
  });
});

describe("World Anvil's TODO list", () => {
  test("is shown with status and priority, and opens the linked article", async () => {
    const todos = [{
      id: "t1", title: "Dustfall Desert", description: "check the dunes",
      status: 2, statusName: "In Review", priority: 1, priorityName: "High",
      article: { id: "a1", title: "Dustfall Desert", slug: "dustfall-desert" },
    }];
    vi.stubGlobal("fetch", vi.fn((url: string, _init?: RequestInit) =>
      Promise.resolve(new Response(JSON.stringify(
        url === "/api/todos" ? { todos }
          : url.includes("/api/titles") ? NO_DRIFT : tasks())))));
    const onOpen = vi.fn();
    render(<Todo onOpen={onOpen} onClose={() => {}} />);
    expect(await screen.findByText(/World Anvil's TODO list/)).toBeDefined();
    expect(screen.getByText("In Review")).toBeDefined();
    expect(screen.getByText("High")).toBeDefined();
    for (const heading of ["Priority", "Status", "Item", "Description", "Article"]) {
      expect(screen.getByRole("columnheader", { name: heading })).toBeDefined();
    }
    expect(screen.getByText("check the dunes")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Dustfall Desert" }));
    expect(onOpen).toHaveBeenCalledWith("dustfall-desert");
  });

  test("is left out when the site cannot be read", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string, _init?: RequestInit) =>
      Promise.resolve(url === "/api/todos"
        ? new Response("offline", { status: 409 })
        : new Response(JSON.stringify(url.includes("/api/titles") ? NO_DRIFT : tasks())))));
    render(<Todo onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText("Norland")).toBeDefined());
    expect(screen.queryByText(/World Anvil's TODO list/)).toBeNull();
  });
});

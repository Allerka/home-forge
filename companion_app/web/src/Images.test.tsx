import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Images from "./Images";
import type { ImageLibrary, LibraryImage } from "./api";

/**
 * The picture library.
 *
 * Reading it is expensive — every image and every article that might hold one,
 * around 260 requests — so the page opens on whatever was last read and only
 * asks again when told to. Nothing here writes to World Anvil, and nothing
 * here deletes: the empty records it finds have to go from the web interface.
 */

function image(over: Partial<LibraryImage> = {}): LibraryImage {
  return {
    id: "1", folder: "-1", created: "2026-01-01 00:00:00", updated: null,
    title: "portrait.png", url: "https://example.invalid/1.png",
    pageUrl: "https://example.invalid/i/1", state: "public", size: 2048,
    empty: false, usedBy: [],
    ...over,
  };
}

function library(over: Partial<ImageLibrary> = {}): ImageLibrary {
  const images = over.images ?? [
    image({ id: "1", title: "used.png", usedBy: [
      { slug: "norland", title: "Norland", label: "Cover" },
    ] }),
    image({ id: "2", title: "spare.png" }),
    image({ id: "3", title: "untitled", size: 0, empty: true }),
  ];
  return {
    read: "2026-09-22 09:01:17",
    failed: [],
    folders: over.folders ?? [
      { id: "-1", title: "Not in a folder", count: 2 },
      { id: "f1", title: "Norland Lineage", count: 1 },
    ],
    counts: {
      images: images.length,
      unused: images.filter((i) => !i.usedBy.length && !i.empty).length,
      empty: images.filter((i) => i.empty).length,
      articlesWithout: 1,
      bytes: 3 * 1024 * 1024,
    },
    images,
    articlesWithout: [{ slug: "eastmarch", title: "Eastmarch" }],
    ...over,
  };
}

function serving(body: ImageLibrary, pulled?: ImageLibrary,
                 fresh: Record<string, unknown> | null = null) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    asked.push(`${method} ${url}`);
    if (url === "/api/images/current") {
      return Promise.resolve(new Response(JSON.stringify(fresh ?? {
        read: body.read, live: body.counts.images, held: body.counts.images,
        gone: [], added: [], current: true,
      }), { status: 200 }));
    }
    return Promise.resolve(new Response(
      JSON.stringify(method === "POST" ? (pulled ?? body) : body), { status: 200 },
    ));
  });
  return asked;
}

function mounted(body = library(), pulled?: ImageLibrary,
                 fresh: Record<string, unknown> | null = null) {
  const asked = serving(body, pulled, fresh);
  const onOpen = vi.fn();
  render(<Images onOpen={onOpen} onClose={() => {}} />);
  return { asked, onOpen };
}

/** The page after its first read has landed; the tabs exist from then on. */
async function ready(body = library(), pulled?: ImageLibrary,
                     fresh: Record<string, unknown> | null = null) {
  const state = mounted(body, pulled, fresh);
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /Everything/ })).toBeDefined(),
  );
  return state;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what it opens on", () => {
  test("the last reading, without asking for a new one", async () => {
    const { asked } = mounted();
    await waitFor(() => expect(screen.getByText(/3 images/)).toBeDefined());
    expect(asked).toContain("GET /api/images");
    expect(asked.some((a) => a.startsWith("POST"))).toBe(false);
    expect(screen.getByText(/read 2026-09-22 09:01:17/)).toBeDefined();
  });

  test("the pictures nothing is holding, since that is the point of it", async () => {
    mounted();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Attached to nothing \(1\)/ }))
        .toBeDefined(),
    );
    expect(screen.getByText("spare.png")).toBeDefined();
    expect(screen.queryByText("used.png")).toBeNull();
  });

  test("a library never read says what reading it costs", async () => {
    mounted(library({ read: null }));
    await waitFor(() => expect(screen.getByText(/Nothing read yet/)).toBeDefined());
    expect(screen.getByText(/around 260 requests/)).toBeDefined();
    expect(screen.getByRole("button", { name: "read the library" })).toBeDefined();
  });

  test("and reading it asks the backend once", async () => {
    const { asked } = mounted(library({ read: null }), library());
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read the library" })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: "read the library" }));
    await waitFor(() => expect(asked).toContain("POST /api/images/pull"));
    await waitFor(() => expect(screen.getByText(/3 images/)).toBeDefined());
  });
});

describe("the four questions", () => {
  test("records holding no file are kept apart from unused pictures", async () => {
    await ready();
    await userEvent.click(screen.getByRole("button", { name: /Holding no file \(1\)/ }));
    expect(screen.getByText("untitled")).toBeDefined();
    expect(screen.getByText("no file")).toBeDefined();
    expect(screen.queryByText("spare.png")).toBeNull();
  });

  test("and say plainly that this tool will not delete them", async () => {
    await ready();
    await userEvent.click(screen.getByRole("button", { name: /Holding no file/ }));
    expect(screen.getByText(/never deletes anything on the site/)).toBeDefined();
  });

  test("articles with no picture open from their names", async () => {
    const { onOpen } = await ready();
    await userEvent.click(
      screen.getByRole("button", { name: /Articles with no picture \(1\)/ }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Eastmarch" }));
    expect(onOpen).toHaveBeenCalledWith("eastmarch");
  });

  test("everything shows the used ones too", async () => {
    await ready();
    await userEvent.click(screen.getByRole("button", { name: /Everything \(3\)/ }));
    expect(screen.getByText("used.png")).toBeDefined();
    expect(screen.getByText("spare.png")).toBeDefined();
  });
});

describe("a picture in the grid", () => {
  test("names what holds it, and opens it", async () => {
    const { onOpen } = await ready();
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    await userEvent.click(screen.getByRole("button", { name: "Norland" }));
    expect(onOpen).toHaveBeenCalledWith("norland");
  });

  test("says how big it is, because that is the cost of it", async () => {
    mounted();
    await waitFor(() => expect(screen.getByText(/2 KB · public/)).toBeDefined());
  });

  test("says the thumbnails are the full pictures", async () => {
    mounted();
    await waitFor(() =>
      expect(screen.getByText(/each thumbnail below is the\s+full picture/))
        .toBeDefined(),
    );
  });
});

describe("folders", () => {
  const filed = [
    image({ id: "1", folder: "f1", title: "lineage.png" }),
    image({ id: "2", folder: "-1", title: "loose.png" }),
  ];

  test("are offered with a count each, and an all", async () => {
    await ready(library({ images: filed }));
    expect(screen.getByRole("button", { name: /Norland Lineage \(1\)/ })).toBeDefined();
    expect(screen.getByRole("button", { name: /Not in a folder \(2\)/ })).toBeDefined();
    expect(screen.getByRole("button", { name: /^all \(2\)/ })).toBeDefined();
  });

  test("picking one narrows the pictures to it", async () => {
    await ready(library({ images: filed }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    expect(screen.getByText("lineage.png")).toBeDefined();
    expect(screen.getByText("loose.png")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: /Norland Lineage/ }));
    expect(screen.getByText("lineage.png")).toBeDefined();
    expect(screen.queryByText("loose.png")).toBeNull();
  });

  test("and all puts them back", async () => {
    await ready(library({ images: filed }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    await userEvent.click(screen.getByRole("button", { name: /Norland Lineage/ }));
    await userEvent.click(screen.getByRole("button", { name: /^all \(2\)/ }));
    expect(screen.getByText("loose.png")).toBeDefined();
  });

  test("a folder with nothing to show in this tab says so", async () => {
    await ready(library({ images: filed }));
    await userEvent.click(screen.getByRole("button", { name: /Holding no file/ }));
    expect(screen.getByText("Nothing here.")).toBeDefined();
  });

  test("the articles tab has no folders to choose between", async () => {
    await ready(library({ images: filed }));
    await userEvent.click(screen.getByRole("button", { name: /Articles with no picture/ }));
    expect(screen.queryByRole("button", { name: /Norland Lineage/ })).toBeNull();
  });
});

describe("every picture is drawn", () => {
  test("all of them, however many there are", async () => {
    const many = Array.from({ length: 30 }, (_, i) =>
      image({ id: String(i), title: `spare-${i}.png` }));
    await ready(library({ images: many }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    expect(screen.getAllByRole("figure").length).toBe(30);
    expect(screen.queryByRole("button", { name: /Show \d+ more/ })).toBeNull();
  });
});

describe("when something went wrong", () => {
  test("what could not be read is named, and the rest still shows", async () => {
    mounted(library({ failed: ["image 8010980: HTTPError", "eastmarch: Timeout"] }));
    await waitFor(() =>
      expect(screen.getByText(/2 could not be read/)).toBeDefined(),
    );
    expect(screen.getByText(/3 images/)).toBeDefined();
  });

  test("a backend that is not there is said in words", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByText("The editor cannot reach its backend.")).toBeDefined(),
    );
  });
});

describe("how far the reading has got", () => {
  test("is shown while one runs", async () => {
    vi.stubGlobal("fetch", (url: string) =>
      Promise.resolve(new Response(JSON.stringify(
        url === "/api/images/progress"
          ? { running: true, phase: "images", done: 42, total: 110 }
          : library({ read: null }),
      ), { status: 200 })));
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText("images 42 of 110")).toBeDefined());
  });

  test("and stops being asked for once it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: false, phase: "", done: 0, total: 0 },
        ), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read again" })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: "read again" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "read again" }))
      .toHaveProperty("disabled", false));
    const so_far = asked.filter((u) => u === "/api/images/progress").length;
    await vi.advanceTimersByTimeAsync(5000);
    expect(asked.filter((u) => u === "/api/images/progress").length).toBe(so_far);
    vi.useRealTimers();
  });

  test("a reading that has not said anything yet shows no figures", async () => {
    await ready(library({ read: null }));
    expect(screen.queryByText(/ of /)).toBeNull();
  });
});

describe("a reading that outlives the page", () => {
  test("one already running is picked up on arrival", async () => {
    vi.stubGlobal("fetch", (url: string) =>
      Promise.resolve(new Response(JSON.stringify(
        url === "/api/images/progress"
          ? { running: true, phase: "articles", done: 97, total: 148 }
          : library(),
      ), { status: 200 })));
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText("articles 97 of 148")).toBeDefined());
    expect(screen.getByRole("button", { name: "reading…" })).toBeDefined();
  });

  test("and the library is read again once it ends", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const state = { running: true };
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: state.running, phase: "articles", done: 148, total: 148 },
        ), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText(/148 of 148/)).toBeDefined());

    state.running = false;
    const before = asked.filter((u) => u === "/api/images").length;
    await vi.advanceTimersByTimeAsync(1600);
    await waitFor(() =>
      expect(asked.filter((u) => u === "/api/images").length).toBeGreaterThan(before),
    );
    expect(screen.queryByText(/148 of 148/)).toBeNull();
    vi.useRealTimers();
  });

  test("nothing running means nothing is claimed to be", async () => {
    await ready();
    expect(screen.queryByRole("button", { name: "reading…" })).toBeNull();
    expect(screen.getByRole("button", { name: "read again" })).toBeDefined();
  });
});

describe("stopping a reading", () => {
  test("is not offered when none is running", async () => {
    await ready();
    expect(screen.queryByRole("button", { name: "stop" })).toBeNull();
  });

  test("asks the backend to stop", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      asked.push(`${init?.method ?? "GET"} ${url}`);
      return Promise.resolve(new Response(JSON.stringify(
        url === "/api/images/progress"
          ? { running: true, phase: "images", done: 5, total: 104 }
          : library(),
      ), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByRole("button", { name: "stop" })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "stop" }));
    await waitFor(() => expect(asked).toContain("POST /api/images/stop"));
  });

  test("a stopped reading says the library is as it was", async () => {
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "POST" && url === "/api/images/pull") {
        return Promise.resolve(new Response(JSON.stringify({
          detail: "The reading was stopped. Nothing was written, so the "
            + "library still says what it said before.",
        }), { status: 409 }));
      }
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: false, phase: "", done: 0, total: 0 }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read again" })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: "read again" }));
    await waitFor(() =>
      expect(screen.getByText(/still says what it said before/)).toBeDefined(),
    );
  });
});

describe("a picture's own details", () => {
  test("open on the title, which is the name that shows", async () => {
    await ready();
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    expect(screen.getByLabelText("Title")).toHaveProperty("value", "spare.png");
  });

  test("offer the credits and the alt text with it", async () => {
    await ready();
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    for (const field of ["Alt text", "Artist", "Where it came from"]) {
      expect(screen.getByLabelText(field)).toBeDefined();
    }
  });

  test("and say the file itself cannot be changed", async () => {
    await ready();
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    expect(screen.getByText(/neither can its filename/)).toBeDefined();
  });

  test("never offer the filename, which World Anvil will not change", async () => {
    await ready();
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    expect(screen.queryByLabelText("Filename")).toBeNull();
    expect(screen.queryByLabelText("filename")).toBeNull();
  });

  test("saving sends what was typed, and nothing else", async () => {
    const sent: { url: string; body: unknown }[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "PUT") {
        sent.push({ url, body: JSON.parse(String(init?.body)) });
        return Promise.resolve(new Response(JSON.stringify({
          id: 2, values: { title: "Renamed.png" }, verified: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: false, phase: "", done: 0, total: 0 }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "details" })[0]).toBeDefined());
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    const title = screen.getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "Renamed.png");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].url).toBe("/api/images/2");
    expect(sent[0].body).toEqual({ values: { title: "Renamed.png" } });
    await waitFor(() => expect(screen.getByText("Renamed.png")).toBeDefined());
  });

  test("a change the site did not keep is said, and the box stays open", async () => {
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "PUT") {
        return Promise.resolve(new Response(JSON.stringify({
          id: 2, values: { title: "" }, verified: false,
        }), { status: 200 }));
      }
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify({
          read: "x", live: 3, held: 3, gone: [], added: [], current: true,
        }), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: false, phase: "", done: 0, total: 0 }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "details" })[0]).toBeDefined());
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(screen.getByText(/took it but did not keep it/)).toBeDefined());
    expect(screen.getByLabelText("Title")).toBeDefined();
  });

  test("cancelling changes nothing", async () => {
    const { asked } = mounted();
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "details" })[0]).toBeDefined());
    await userEvent.click(screen.getAllByRole("button", { name: "details" })[0]);
    await userEvent.type(screen.getByLabelText("Title"), "xyz");
    await userEvent.click(screen.getByRole("button", { name: "cancel" }));
    expect(screen.queryByLabelText("Title")).toBeNull();
    expect(asked.some((a) => a.startsWith("PUT"))).toBe(false);
  });
});

describe("ordering the grid", () => {
  const many = [
    image({ id: "1", title: "zebra.png", created: "2026-01-01", size: 10 }),
    image({ id: "2", title: "apple.png", created: "2026-06-01", size: 900 }),
    image({ id: "3", title: "mango.png", created: "2026-03-01", size: 400,
            usedBy: [{ slug: "norland", title: "Norland", label: "Cover" }] }),
  ];
  const names = () =>
    screen.getAllByRole("figure").map((f) => f.textContent?.split(".png")[0] + ".png");

  async function grid() {
    await ready(library({ images: many }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
  }

  test("opens on the unused, which is what the page is for", async () => {
    await grid();
    expect(names()[2]).toContain("mango");
  });

  test("by name", async () => {
    await grid();
    await userEvent.selectOptions(screen.getByLabelText("sort"), "name");
    expect(names().map((n) => n.split(".")[0])).toEqual(["apple", "mango", "zebra"]);
  });

  test("newest first", async () => {
    await grid();
    await userEvent.selectOptions(screen.getByLabelText("sort"), "newest");
    expect(names().map((n) => n.split(".")[0])).toEqual(["apple", "mango", "zebra"]);
  });

  test("oldest first", async () => {
    await grid();
    await userEvent.selectOptions(screen.getByLabelText("sort"), "oldest");
    expect(names().map((n) => n.split(".")[0])).toEqual(["zebra", "mango", "apple"]);
  });

  test("largest first", async () => {
    await grid();
    await userEvent.selectOptions(screen.getByLabelText("sort"), "largest");
    expect(names().map((n) => n.split(".")[0])).toEqual(["apple", "mango", "zebra"]);
  });

  test("a picture with no date sorts last either way, not first", async () => {
    await ready(library({
      images: [image({ id: "9", title: "dateless.png", created: null }),
               image({ id: "8", title: "dated.png", created: "2026-02-02" })],
    }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    for (const order of ["newest", "oldest"]) {
      await userEvent.selectOptions(screen.getByLabelText("sort"), order);
      expect(names()[1]).toContain("dateless");
    }
  });

  test("the date is on the thumbnail, so the order can be seen", async () => {
    await grid();
    expect(screen.getByText(/2026-06-01/)).toBeDefined();
  });

  test("sorting and folders work together", async () => {
    await ready(library({
      images: [image({ id: "1", folder: "f1", title: "zebra.png" }),
               image({ id: "2", folder: "f1", title: "apple.png" }),
               image({ id: "3", folder: "-1", title: "mango.png" })],
    }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    await userEvent.selectOptions(screen.getByLabelText("sort"), "name");
    await userEvent.click(screen.getByRole("button", { name: /Norland Lineage/ }));
    expect(names().map((n) => n.split(".")[0])).toEqual(["apple", "zebra"]);
  });
});

describe("when the site has moved on since the reading", () => {
  const stale = {
    read: "2026-09-22 11:25:20", live: 2, held: 3,
    gone: [{ id: "9", title: "deleted.png" }], added: [], current: false,
  };

  test("says so, and names what went", async () => {
    await ready(library(), undefined, stale);
    await waitFor(() =>
      expect(screen.getByText(/The site has changed since this was read/))
        .toBeDefined());
    expect(screen.getByText(/1 deleted there: deleted.png/)).toBeDefined();
  });

  test("and offers to read it again from there", async () => {
    const { asked } = await ready(library(), undefined, stale);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read it again" })).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "read it again" }));
    await waitFor(() => expect(asked).toContain("POST /api/images/pull"));
  });

  test("counts additions as well as deletions", async () => {
    await ready(library(), undefined, { ...stale, gone: [], added: ["11", "12"] });
    await waitFor(() => expect(screen.getByText(/2 added there/)).toBeDefined());
  });

  test("a library that still matches says nothing at all", async () => {
    await ready();
    expect(screen.queryByText(/The site has changed/)).toBeNull();
  });

  test("and nothing is claimed while a reading is running", async () => {
    vi.stubGlobal("fetch", (url: string) => {
      if (url === "/api/images/current") {
        return Promise.resolve(new Response(JSON.stringify(stale), { status: 200 }));
      }
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: true, phase: "images", done: 5, total: 99 }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(library()), { status: 200 }));
    });
    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText("images 5 of 99")).toBeDefined());
    expect(screen.queryByText(/The site has changed/)).toBeNull();
  });
});

describe("what holds a picture, when it is not an article", () => {
  const onMap = image({
    id: "5", title: "Westfall Base.png",
    usedBy: [{ slug: null, title: "Westfall Region", label: "base image" }],
  });

  test("a map is named, with what it holds the picture as", async () => {
    await ready(library({ images: [onMap] }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    expect(screen.getByText("Westfall Region · base image")).toBeDefined();
  });

  test("and is not offered as something to open, because it does not", async () => {
    const { onOpen } = await ready(library({ images: [onMap] }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    expect(screen.queryByRole("button", { name: "Westfall Region" })).toBeNull();
    expect(onOpen).not.toHaveBeenCalled();
  });

  test("a picture a map holds is not called unused", async () => {
    await ready(library({
      images: [onMap],
      counts: { images: 1, unused: 0, empty: 0, articlesWithout: 0, bytes: 1 },
    }));
    expect(screen.getByRole("button", { name: /Attached to nothing \(0\)/ }))
      .toBeDefined();
  });

  test("an article still opens from the same list", async () => {
    const { onOpen } = await ready(library({
      images: [image({
        id: "6", title: "both.png",
        usedBy: [
          { slug: null, title: "World Map", label: "base image" },
          { slug: "norland", title: "Norland", label: "Cover" },
        ],
      })],
    }));
    await userEvent.click(screen.getByRole("button", { name: /Everything/ }));
    await userEvent.click(screen.getByRole("button", { name: "Norland" }));
    expect(onOpen).toHaveBeenCalledWith("norland");
    expect(screen.getByText("World Map · base image")).toBeDefined();
  });
});


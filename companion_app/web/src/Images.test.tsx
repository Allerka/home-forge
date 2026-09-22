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
    id: "1", folder: "-1", title: "portrait.png", url: "https://example.invalid/1.png",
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

function serving(body: ImageLibrary, pulled?: ImageLibrary) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    asked.push(`${method} ${url}`);
    return Promise.resolve(new Response(
      JSON.stringify(method === "POST" ? (pulled ?? body) : body), { status: 200 },
    ));
  });
  return asked;
}

function mounted(body = library(), pulled?: ImageLibrary) {
  const asked = serving(body, pulled);
  const onOpen = vi.fn();
  render(<Images onOpen={onOpen} onClose={() => {}} />);
  return { asked, onOpen };
}

/** The page after its first read has landed; the tabs exist from then on. */
async function ready(body = library(), pulled?: ImageLibrary) {
  const state = mounted(body, pulled);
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
    expect(asked).toEqual(["GET /api/images"]);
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
  test("is asked for while it runs, and shown", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let settle: ((v: Response) => void) | null = null;
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      asked.push(`${method} ${url}`);
      if (url === "/api/images/progress") {
        return Promise.resolve(new Response(JSON.stringify(
          { running: true, phase: "images", done: 42, total: 110 },
        ), { status: 200 }));
      }
      if (method === "POST") {
        return new Promise<Response>((r) => { settle = r; });
      }
      return Promise.resolve(new Response(JSON.stringify(library({ read: null })),
        { status: 200 }));
    });

    render(<Images onOpen={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "read the library" })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: "read the library" }));
    await vi.advanceTimersByTimeAsync(1600);
    await waitFor(() => expect(screen.getByText("images 42 of 110")).toBeDefined());
    expect(asked).toContain("GET /api/images/progress");

    settle!(new Response(JSON.stringify(library()), { status: 200 }));
    await waitFor(() => expect(screen.queryByText(/42 of 110/)).toBeNull());
    vi.useRealTimers();
  });

  test("and stops being asked for once it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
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


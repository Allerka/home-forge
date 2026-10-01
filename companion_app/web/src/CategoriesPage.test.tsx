import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import CategoriesPage from "./CategoriesPage";

/**
 * Categories belong to the world, not to any article, so everything here is
 * dangerous in the same way: one press changes how a whole shelf of articles
 * is filed.
 *
 * The rename and the move are the parts worth guarding. A category path is
 * how frontmatter names a category, so changing one on the site alone orphans
 * every article below it. What must hold: the plan is read before the change
 * is offered, the count of files it will rewrite is in the question, and
 * answering no sends nothing.
 */

const categories = [
  { id: "1", title: "Locations", path: "Locations", articles: 0 },
  { id: "2", title: "Nations", path: "Locations / Nations", articles: 0 },
  { id: "3", title: "Norland", path: "Locations / Nations / Norland", articles: 0 },
  { id: "4", title: "Eastland", path: "Locations / Eastland", articles: 1,
    redirect: { id: "eastland-id", title: "Eastland" } },
  { id: "5", title: "People", path: "People", articles: 0, state: "public" },
  { id: "6", title: "Atlas", path: "Atlas", articles: 0, state: "private" },
];

const entities = [
  { slug: "eastland", title: "Eastland", wa_id: "eastland-id", category: "Locations / Eastland" },
  { slug: "norland", title: "Norland", wa_id: "norland-id", category: "Locations / Eastland" },
  { slug: "draft", title: "Draft", wa_id: null, category: "Locations / Gone" },
];

type Sent = { url: string; method: string; body: Record<string, unknown> | undefined };

function serving(plan: Record<string, unknown> = {}) {
  const sent: Sent[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const method = init?.method ?? "GET";
    if (method !== "GET") sent.push({ url, method, body });
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url === "/api/categories" && method === "GET") {
      return answer({ categories, eras: [], statuses: [], editable: [] });
    }
    if (url === "/api/entities") return answer({ entities, folders: [], templates: [] });
    if (url === "/api/categories" && method === "POST") {
      return answer({ id: "new", title: body!.title,
                      path: body!.parent ? `${body!.parent} / ${body!.title}` : body!.title });
    }
    if (url === "/api/categories/refresh") {
      return answer({
        categories: 5,
        renamed: [{ from: "People / Westerra People", to: "People / Westerra" }],
        added: [], gone: [],
        rewritten: [{ slug: "charles-vii", was: "People / Westerra People",
                      becomes: "People / Westerra" }],
        commit: { committed: true, sha: "abc1234" },
      });
    }
    if (url === "/api/categories/delete") {
      return answer({ path: body!.path, id: "x", deleted: true, already: false });
    }
    if (url === "/api/categories/redirect") {
      const article = entities.find((e) => e.wa_id === body!.article);
      return answer({ path: body!.path, id: "c",
                      redirect: article ? { id: article.wa_id, title: article.title } : null });
    }
    return answer({
      path: "Locations / Nations / Norland", id: "3",
      becomes: "Locations / Eastland / Norland", moves: true,
      rewrites: [{ slug: "x", was: "Locations / Nations / Norland",
                   becomes: "Locations / Eastland / Norland" }],
      descendants: [], renamed: true, rewritten: ["x"],
      commit: { committed: true, sha: "abc1234" },
      ...plan,
    });
  });
  return sent;
}

async function mounted(plan: Record<string, unknown> = {}) {
  const sent = serving(plan);
  const onChanged = vi.fn();
  const onOpen = vi.fn();
  render(<CategoriesPage onClose={() => {}} onOpen={onOpen} onChanged={onChanged} />);
  await screen.findByText("Nations");
  return { sent, onChanged, onOpen };
}

/** The row for one category, found by its title. */
function row(title: string) {
  return screen.getByText(title, { selector: "span.font-medium" }).parentElement!;
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  // Folding, sorting and showing articles are remembered between visits.
  window.localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** The category titles in the order the tree draws them. */
function drawn() {
  return Array.from(document.querySelectorAll("span.font-medium")).map((e) => e.textContent);
}

describe("the tree", () => {
  test("shows each category with what is filed in it, and what it opens", async () => {
    await mounted();
    expect(within(row("Eastland")).getByText("opens Eastland")).toBeDefined();
    expect(within(row("Eastland")).getByTitle("2 articles filed here").textContent).toBe("2");
    expect(within(row("Locations")).getByText("2 in all")).toBeDefined();
    // Nations holds a category and nothing else, and none of it holds anything.
    expect(within(row("Nations")).getByText("empty")).toBeDefined();
    expect(within(row("People")).getByText("empty")).toBeDefined();
  });

  test("shows the articles on asking, under their category, and opens one", async () => {
    const { onOpen } = await mounted();
    expect(screen.queryByRole("button", { name: "Norland" })).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: "show articles" }));
    await userEvent.click(screen.getByRole("button", { name: "Norland" }));
    expect(onOpen).toHaveBeenCalledWith("norland");
  });

  test("folds a category away, and unfolds it", async () => {
    await mounted();
    expect(drawn()).toContain("Eastland");
    await userEvent.click(screen.getByRole("button", { name: "fold Locations" }));
    expect(drawn()).not.toContain("Eastland");
    expect(drawn()).toContain("Locations");
    await userEvent.click(screen.getByRole("button", { name: "unfold Locations" }));
    expect(drawn()).toContain("Eastland");
  });

  test("folds and unfolds everything at once", async () => {
    await mounted();
    await userEvent.click(screen.getByRole("button", { name: "fold all" }));
    expect(drawn()).toEqual(["Atlas", "Locations", "People"]);
    await userEvent.click(screen.getByRole("button", { name: "unfold all" }));
    expect(drawn()).toContain("Norland");
  });

  test("sorts siblings by name, or by how much they hold", async () => {
    await mounted();
    expect(drawn()).toEqual(["Atlas", "Locations", "Nations", "Norland", "Eastland", "People"]);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "sort" }), "size");
    // Eastland holds two articles and Nations none, so Eastland comes first.
    expect(drawn()).toEqual(["Locations", "Eastland", "Nations", "Norland", "Atlas", "People"]);
  });

  test("names files filed somewhere World Anvil does not have", async () => {
    await mounted();
    expect(screen.getByText(/Draft \(Locations \/ Gone\)/)).toBeDefined();
  });
});

describe("moving one", () => {
  async function planned(plan: Record<string, unknown> = {}) {
    const served = await mounted(plan);
    await userEvent.click(within(row("Norland")).getByRole("button", { name: "move" }));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /file it inside/ }), "Locations / Eastland");
    await userEvent.click(screen.getByRole("button", { name: "What would change?" }));
    if (plan.moves !== false) {
      await screen.findByRole("button", { name: /^Move, and rewrite 1/ });
    }
    return served;
  }

  test("offers only places it can go: never itself or what is inside it", async () => {
    await mounted();
    await userEvent.click(within(row("Nations")).getByRole("button", { name: "move" }));
    const offered = Array.from(screen.getByRole("combobox", { name: /file it inside/ }).querySelectorAll("option"))
      .map((o) => o.value);
    expect(offered).not.toContain("Locations / Nations");
    expect(offered).not.toContain("Locations / Nations / Norland");
    expect(offered).toEqual(["", "Atlas", "Locations", "Locations / Eastland", "People"]);
    // It starts where it is.
    expect(screen.getByRole("combobox", { name: /file it inside/ })).toHaveProperty("value", "Locations");
  });

  test("reads the plan first and sends the new parent without a title", async () => {
    const { sent } = await planned();
    expect(sent).toEqual([{ url: "/api/categories/plan", method: "POST",
                            body: { path: "Locations / Nations / Norland", title: "",
                                    parent: "Locations / Eastland" } }]);
    await userEvent.click(screen.getByRole("button", { name: /^Move, and rewrite 1/ }));
    await waitFor(() => expect(sent.some((s) => s.method === "PATCH")).toBe(true));
    expect(sent.find((s) => s.method === "PATCH")!.body)
      .toEqual({ path: "Locations / Nations / Norland", title: "", parent: "Locations / Eastland" });
  });

  test("the question carries the count, and answering no sends nothing", async () => {
    const asked = vi.fn((_message?: string) => false);
    vi.stubGlobal("confirm", asked);
    const { sent } = await planned();
    await userEvent.click(screen.getByRole("button", { name: /^Move, and rewrite 1/ }));
    const question = String(asked.mock.calls[0][0]);
    expect(question).toMatch(/Move Locations \/ Nations \/ Norland to Locations \/ Eastland \/ Norland/);
    expect(question).toMatch(/1 file will be rewritten/);
    expect(sent.some((s) => s.method === "PATCH")).toBe(false);
  });

  test("answering yes says what moved, and tells the editor", async () => {
    const { onChanged } = await planned();
    await userEvent.click(screen.getByRole("button", { name: /^Move, and rewrite 1/ }));
    await screen.findByText(/is now Locations \/ Eastland \/ Norland, and 1 file says so \(abc1234\)/);
    expect(onChanged).toHaveBeenCalledWith({
      from: "Locations / Nations / Norland", to: "Locations / Eastland / Norland" });
  });

  test("a move to where it already is offers no button", async () => {
    await planned({ moves: false });
    await screen.findByText(/That is where it is already/);
    expect(screen.queryByRole("button", { name: /^Move, and rewrite/ })).toBeNull();
  });
});

describe("renaming one", () => {
  test("needs a title, and sends no parent", async () => {
    const { sent } = await mounted();
    await userEvent.click(within(row("Nations")).getByRole("button", { name: "rename" }));
    expect(screen.getByRole("button", { name: "What would change?" }))
      .toHaveProperty("disabled", true);
    await userEvent.type(screen.getByRole("textbox"), "Realms");
    await userEvent.click(screen.getByRole("button", { name: "What would change?" }));
    await screen.findByRole("button", { name: /^Rename, and rewrite/ });
    expect(sent[0].body).toEqual({ path: "Locations / Nations", title: "Realms", parent: null });
  });

  test("says when World Anvil stored a title other than the one sent", async () => {
    await mounted({ becomes: "Locations / Westerra People",
                    asked: "Locations / Westerra (People)", verified: false });
    await userEvent.click(within(row("Nations")).getByRole("button", { name: "rename" }));
    await userEvent.type(screen.getByRole("textbox"), "Westerra (People)");
    await userEvent.click(screen.getByRole("button", { name: "What would change?" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Rename, and rewrite/ }));
    await screen.findByText(/stored it as “Westerra People”, not “Westerra \(People\)”/);
    expect(screen.getByText(/no longer allows parentheses/)).toBeDefined();
  });
});

describe("making one", () => {
  test("inside a category, from its row", async () => {
    const { sent, onChanged } = await mounted();
    await userEvent.click(within(row("Eastland")).getByRole("button", { name: "new inside" }));
    await userEvent.type(screen.getByRole("textbox"), "Eastmarch");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await screen.findByText(/Made Locations \/ Eastland \/ Eastmarch\. It is private/);
    expect(sent[0].body).toEqual({ title: "Eastmarch", parent: "Locations / Eastland" });
    expect(onChanged).toHaveBeenCalledWith({ from: "", to: "Locations / Eastland / Eastmarch" });
  });

  test("at the top level, from the header", async () => {
    const { sent } = await mounted();
    await userEvent.click(screen.getByRole("button", { name: "New top-level category" }));
    expect(screen.getByRole("button", { name: "Make it" })).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByRole("textbox"), "Vehicles");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ title: "Vehicles", parent: "" });
  });
});

describe("what a category opens", () => {
  test("offers the article sharing its title, and sends its id", async () => {
    const { sent } = await mounted();
    await userEvent.click(within(row("Norland")).getByRole("button", { name: "open an article" }));
    const opens = screen.getByRole("combobox", { name: /^opens/ }) as HTMLSelectElement;
    expect(opens.value).toBe("norland-id");
    // Only articles World Anvil has can be opened.
    expect(Array.from(opens.options).map((o) => o.text))
      .toEqual(["(its own page)", "Norland", "Eastland"]);
    await userEvent.click(screen.getByRole("button", { name: "Set it" }));
    await screen.findByText("Locations / Nations / Norland now opens Norland.");
    expect(sent[0]).toEqual({ url: "/api/categories/redirect", method: "PUT",
                              body: { path: "Locations / Nations / Norland",
                                      article: "norland-id" } });
  });

  test("setting what it opens already offers nothing; clearing sends empty", async () => {
    const { sent } = await mounted();
    await userEvent.click(within(row("Eastland")).getByRole("button", { name: "open an article" }));
    expect(screen.getByRole("button", { name: "Set it" })).toHaveProperty("disabled", true);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /^opens/ }), "");
    await userEvent.click(screen.getByRole("button", { name: "Set it" }));
    await screen.findByText(/opens its own page again/);
    expect(sent[0].body).toEqual({ path: "Locations / Eastland", article: "" });
  });
});

describe("reading them again", () => {
  test("says what was renamed on the site, and that the files followed", async () => {
    const { sent, onChanged } = await mounted();
    await userEvent.click(screen.getByRole("button", { name: "Read again" }));
    await screen.findByText(/People \/ Westerra People is now People \/ Westerra/);
    expect(screen.getByText(/1 file moved with it \(abc1234\)/)).toBeDefined();
    expect(sent.map((s) => s.url)).toEqual(["/api/categories/refresh"]);
    expect(onChanged).toHaveBeenCalledWith({ from: "", to: "" });
  });
});

describe("dragging", () => {
  /** A stand-in for the browser's drag data, which jsdom does not have. */
  const carrying = () => ({ dataTransfer: { setData: () => {}, effectAllowed: "", dropEffect: "" } });

  function drag(from: HTMLElement, to: HTMLElement) {
    fireEvent.dragStart(from, carrying());
    fireEvent.dragOver(to, carrying());
    fireEvent.drop(to, carrying());
    fireEvent.dragEnd(from, carrying());
  }

  const settle = () => new Promise((r) => setTimeout(r, 20));

  test("a category dropped on another is planned, asked about, then moved", async () => {
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent, onChanged } = await mounted();
    drag(row("Norland"), row("Eastland"));
    await waitFor(() => expect(sent.some((s) => s.method === "PATCH")).toBe(true));
    expect(sent.map((s) => [s.url, s.body])).toEqual([
      ["/api/categories/plan", { path: "Locations / Nations / Norland", title: "",
                                 parent: "Locations / Eastland" }],
      ["/api/categories", { path: "Locations / Nations / Norland", title: "",
                            parent: "Locations / Eastland" }],
    ]);
    expect(String(asked.mock.calls[0][0])).toMatch(/1 file will be rewritten/);
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith({
      from: "Locations / Nations / Norland", to: "Locations / Eastland / Norland" }));
  });

  test("says what it is doing while the move is on its way", async () => {
    // A move once took 36 seconds with nothing on the page, and was taken for
    // one that had failed.
    await mounted();
    const ordinary = globalThis.fetch;
    let release = () => {};
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
      init?.method === "PATCH"
        ? new Promise<Response>((resolve) => {
            release = () => resolve(ordinary(url, init) as unknown as Response);
          })
        : ordinary(url, init));
    drag(row("Norland"), row("Eastland"));
    const status = await screen.findByRole("status");
    expect(status.textContent).toMatch(
      /Moving Locations \/ Nations \/ Norland to Locations \/ Eastland \/ Norland on World Anvil/);
    release();
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
    await screen.findByText(/is now Locations \/ Eastland \/ Norland/);
  });

  test("answering no to a drop sends nothing past the plan", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await mounted();
    drag(row("Norland"), row("Eastland"));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].url).toBe("/api/categories/plan");
    await settle();
    expect(sent.some((s) => s.method === "PATCH")).toBe(false);
  });

  test("a category cannot land inside itself, or where it already is", async () => {
    const { sent } = await mounted();
    drag(row("Nations"), row("Norland"));
    drag(row("Norland"), row("Nations"));
    await settle();
    expect(sent).toEqual([]);
  });

  test("a nested category can be dropped at the top level", async () => {
    const { sent } = await mounted();
    fireEvent.dragStart(row("Eastland"), carrying());
    const zone = screen.getByText("Drop here to make it a top-level category");
    fireEvent.dragOver(zone, carrying());
    fireEvent.drop(zone, carrying());
    await waitFor(() => expect(sent.length).toBeGreaterThan(0));
    expect(sent[0].body).toEqual({ path: "Locations / Eastland", title: "", parent: "" });
  });

  test("an article dropped on a category is saved there, then moved on the site", async () => {
    const { sent } = await mounted();
    await userEvent.click(screen.getByRole("checkbox", { name: "show articles" }));
    const article = screen.getByRole("button", { name: "Norland" }).closest("li")!;
    drag(article, row("People"));
    await waitFor(() => expect(sent.length).toBe(2));
    expect(sent.map((s) => [s.method, s.url, s.body])).toEqual([
      ["PUT", "/api/entities/norland/frontmatter", { values: { wa_category: "People" } }],
      ["POST", "/api/entities/norland/category", undefined],
    ]);
    await screen.findByText(/Filed Norland under People\. World Anvil has it there too\./);
  });

  test("an article is not dropped back where it is", async () => {
    const { sent } = await mounted();
    await userEvent.click(screen.getByRole("checkbox", { name: "show articles" }));
    const article = screen.getByRole("button", { name: "Norland" }).closest("li")!;
    drag(article, row("Eastland"));
    await settle();
    expect(sent).toEqual([]);
  });
});

describe("deleting one", () => {
  /**
   * A category made by mistake is private, and World Anvil's own pages would
   * have it published before it could be deleted there. Only a category that
   * is unpublished and holds nothing is offered; one with articles or
   * categories in it, or one that is public, is deleted on the site.
   */
  const offered = (title: string) =>
    within(row(title)).queryByRole("button", { name: "delete" }) !== null;

  test("is offered only for an empty category that is not public", async () => {
    await mounted();
    expect(offered("Atlas")).toBe(true);
    // Empty, and its state not yet recorded: World Anvil is asked first.
    expect(offered("Norland")).toBe(true);
    expect(offered("People")).toBe(false);
    expect(offered("Nations")).toBe(false);
    expect(offered("Eastland")).toBe(false);
    expect(within(row("Atlas")).getByText("unpublished")).toBeDefined();
  });

  test("asks first, then sends the path and says it is gone", async () => {
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent, onChanged } = await mounted();
    await userEvent.click(within(row("Atlas")).getByRole("button", { name: "delete" }));
    expect(String(asked.mock.calls[0][0])).toMatch(/Delete Atlas from World Anvil\?/);
    expect(String(asked.mock.calls[0][0])).toMatch(/cannot be undone/);
    await screen.findByText("Deleted Atlas.");
    expect(sent).toEqual([{ url: "/api/categories/delete", method: "POST",
                            body: { path: "Atlas" } }]);
    expect(onChanged).toHaveBeenCalledWith({ from: "", to: "" });
  });

  test("answering no sends nothing", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await mounted();
    await userEvent.click(within(row("Atlas")).getByRole("button", { name: "delete" }));
    expect(sent).toEqual([]);
  });
});

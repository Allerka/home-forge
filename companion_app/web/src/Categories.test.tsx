import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Categories from "./Categories";

/**
 * Categories belong to the world, not to the article they are edited from, so
 * everything here is dangerous in the same way: one press changes how a whole
 * shelf of articles is filed.
 *
 * The rename is the part worth guarding. A category path is how frontmatter
 * names a category, so renaming one on the site alone orphans every article
 * below it. What must hold: the plan is read before the rename is offered, the
 * count of files it will rewrite is in the question, and answering no sends
 * nothing.
 */

const paths = [
  "Locations",
  "Locations / Nations",
  "Locations / Nations / Coastal",
  "Characters",
];

function serving(plan: Partial<Record<string, unknown>> = {}) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    sent.push({
      url,
      method: init?.method ?? "GET",
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    });
    const body = init?.body ? JSON.parse(String(init.body)) : {};
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url === "/api/categories" && init?.method === "POST") {
      return answer({
        id: "new",
        title: (body as { title: string }).title,
        path: (body as { parent?: string }).parent
          ? `${(body as { parent: string }).parent} / ${(body as { title: string }).title}`
          : (body as { title: string }).title,
        state: "private",
      });
    }
    return answer({
      path: "Locations / Nations",
      id: "2",
      becomes: "Locations / Realms",
      moves: true,
      rewrites: [
        { slug: "norland", was: "Locations / Nations", becomes: "Locations / Realms" },
        { slug: "eastmarch", was: "Locations / Nations", becomes: "Locations / Realms" },
      ],
      descendants: ["Locations / Nations / Coastal"],
      renamed: true,
      rewritten: ["norland", "eastmarch"],
      commit: { committed: true, sha: "abc1234" },
      ...plan,
    });
  });
  return { fetcher, sent };
}

function mounted(plan: Partial<Record<string, unknown>> = {}) {
  const served = serving(plan);
  vi.stubGlobal("fetch", served.fetcher);
  const onChanged = vi.fn();
  render(<Categories paths={paths} onChanged={onChanged} />);
  return { ...served, onChanged };
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("making one", () => {
  test("sends the title and where it goes", async () => {
    const { sent } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    await userEvent.type(screen.getByRole("textbox"), "Realms");
    await userEvent.selectOptions(screen.getByRole("combobox"), "Locations");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));

    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("POST");
    expect(sent[0].body).toEqual({ title: "Realms", parent: "Locations" });
  });

  test("a top-level one has no parent", async () => {
    const { sent } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    await userEvent.type(screen.getByRole("textbox"), "Vehicles");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ title: "Vehicles", parent: "" });
  });

  test("says it arrives private, because it does", async () => {
    const { onChanged } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    await userEvent.type(screen.getByRole("textbox"), "Realms");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await waitFor(() => expect(screen.getByText(/private until you publish/)).toBeDefined());
    expect(onChanged).toHaveBeenCalled();
  });

  test("an unnamed category cannot be made", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    expect(screen.getByRole("button", { name: "Make it" })).toHaveProperty("disabled", true);
  });

  test("a name World Anvil already holds is reported in words", async () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(
        new Response(JSON.stringify({ detail: "'Locations' already exists" }), {
          status: 409,
        }),
      ),
    );
    render(<Categories paths={paths} onChanged={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    await userEvent.type(screen.getByRole("textbox"), "Locations");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await waitFor(() =>
      expect(screen.getByText("'Locations' already exists")).toBeDefined(),
    );
  });
});

describe("renaming one", () => {
  /** Open the rename form and read the plan for it. */
  async function planned(plan: Partial<Record<string, unknown>> = {}) {
    const served = mounted(plan);
    await userEvent.click(screen.getByRole("button", { name: "rename one" }));
    await userEvent.selectOptions(
      screen.getByRole("combobox"),
      "Locations / Nations",
    );
    await userEvent.type(screen.getByRole("textbox"), "Realms");
    await userEvent.click(screen.getByRole("button", { name: "What would change?" }));
    return served;
  }

  test("reads what would change before offering to do it", async () => {
    const { sent } = await planned();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Rename, and rewrite 2/ }),
      ).toBeDefined(),
    );
    expect(sent.map((s) => s.url)).toEqual(["/api/categories/plan"]);
    expect(sent[0].body).toEqual({
      path: "Locations / Nations",
      title: "Realms",
      parent: null,
    });
  });

  test("counts the files it will rewrite, and the categories that ride along", async () => {
    await planned();
    await waitFor(() =>
      expect(screen.getByText(/2 files name it and will be rewritten/)).toBeDefined(),
    );
    expect(screen.getByText(/1 category filed inside it moves with it/)).toBeDefined();
  });

  test("a category nothing is filed under says so rather than a bare zero", async () => {
    await planned({ rewrites: [], descendants: [] });
    await waitFor(() =>
      expect(screen.getByText(/No article is filed there/)).toBeDefined(),
    );
  });

  test("a rename that changes nothing offers no button", async () => {
    await planned({ moves: false });
    await waitFor(() =>
      expect(screen.getByText(/That is where it is already/)).toBeDefined(),
    );
    expect(screen.queryByRole("button", { name: /^Rename, and rewrite/ })).toBeNull();
  });

  test("asks first, and the question carries the count", async () => {
    const asked = vi.fn((_message?: string) => true);
    vi.stubGlobal("confirm", asked);
    await planned();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Rename, and rewrite 2/ })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: /Rename, and rewrite 2/ }));
    const question = String(asked.mock.calls[0][0]);
    expect(question).toMatch(/Locations \/ Nations/);
    expect(question).toMatch(/Locations \/ Realms/);
    expect(question).toMatch(/2 files will be rewritten/);
  });

  test("answering no sends nothing at all", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await planned();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Rename, and rewrite 2/ })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: /Rename, and rewrite 2/ }));
    expect(sent.some((s) => s.method === "PATCH")).toBe(false);
  });

  test("answering yes says what moved and where the commit went", async () => {
    const { sent, onChanged } = await planned();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Rename, and rewrite 2/ })).toBeDefined(),
    );
    await userEvent.click(screen.getByRole("button", { name: /Rename, and rewrite 2/ }));
    await waitFor(() => expect(screen.getByText(/2 files say so/)).toBeDefined());
    expect(screen.getByText(/abc1234/)).toBeDefined();
    expect(sent.some((s) => s.method === "PATCH")).toBe(true);
    expect(onChanged).toHaveBeenCalled();
  });

  test("a category cannot be filed inside itself", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "rename one" }));
    await userEvent.selectOptions(
      screen.getAllByRole("combobox")[0],
      "Locations / Nations",
    );
    await userEvent.click(screen.getByRole("checkbox"));

    const inside = screen.getAllByRole("combobox")[1];
    const offered = Array.from(inside.querySelectorAll("option")).map((o) => o.value);
    expect(offered).not.toContain("Locations / Nations");
    expect(offered).not.toContain("Locations / Nations / Coastal");
    expect(offered).toContain("Characters");
  });

  test("moving without renaming is allowed; neither is not", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "rename one" }));
    expect(screen.getByRole("button", { name: "What would change?" }))
      .toHaveProperty("disabled", true);
    await userEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("button", { name: "What would change?" }))
      .toHaveProperty("disabled", false);
  });

  test("changing the target after reading a plan puts the plan away", async () => {
    await planned();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Rename, and rewrite 2/ })).toBeDefined(),
    );
    await userEvent.type(screen.getByRole("textbox"), "x");
    expect(screen.queryByRole("button", { name: /^Rename, and rewrite/ })).toBeNull();
    expect(screen.getByRole("button", { name: "What would change?" })).toBeDefined();
  });
});

describe("when World Anvil stores something other than what was sent", () => {
  /**
   * Through its API World Anvil drops parentheses from a title: "Westerra
   * (People)" was stored as "Westerra People". The panel said the rename had
   * gone through as asked, and a file then saved with the asked-for path named
   * a category that did not exist.
   */
  test("a made category says what it was stored as", async () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response(JSON.stringify({
        id: "n", title: "Westerra People", path: "People / Westerra People",
        verified: false, asked: "Westerra (People)",
      }), { status: 200 })));
    const onChanged = vi.fn();
    render(<Categories paths={paths} onChanged={onChanged} />);
    await userEvent.click(screen.getByRole("button", { name: "new category" }));
    await userEvent.type(screen.getByRole("textbox"), "Westerra (People)");
    await userEvent.click(screen.getByRole("button", { name: "Make it" }));
    await waitFor(() =>
      expect(screen.getByText(/stored it as “Westerra People”, not “Westerra \(People\)”/))
        .toBeDefined());
    expect(screen.getByText(/no longer allows parentheses/)).toBeDefined();
    // And the article is offered the path that exists.
    expect(onChanged).toHaveBeenCalledWith({ from: "", to: "People / Westerra People" });
  });

  test("so does a renamed one, and it reports the path that exists", async () => {
    const { onChanged } = mounted({
      becomes: "Locations / Westerra People",
      asked: "Locations / Westerra (People)",
      verified: false,
    });
    await userEvent.click(screen.getByRole("button", { name: "rename one" }));
    await userEvent.type(screen.getByRole("textbox"), "Westerra (People)");
    await userEvent.click(screen.getByRole("button", { name: "What would change?" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Rename, and rewrite/ }));
    await waitFor(() =>
      expect(screen.getByText(/stored it as “Westerra People”/)).toBeDefined());
    expect(onChanged).toHaveBeenCalledWith({
      from: "Locations / Nations", to: "Locations / Westerra People" });
  });
});

describe("what a category opens", () => {
  /**
   * A category can open an article in place of its own page, which is how the
   * Eastland category and the Eastland article become one place. It is a write to
   * the world like the rest, so what must hold: the article offered first is
   * the one sharing the category's title, the choice sent is the article's
   * World Anvil id, and setting what is already set offers no button.
   */
  const continents = ["Locations", "Locations / Eastland", "Locations / Westland"];
  const listed = {
    entities: [
      { slug: "eastland", title: "Eastland", wa_id: "eastland-id" },
      { slug: "westland", title: "Westland", wa_id: "westland-id" },
      { slug: "draft", title: "Draft", wa_id: null },
    ],
    folders: [],
    templates: [],
  };

  function opening(redirects: Record<string, { id: string; title: string } | null> = {}) {
    const sent: { url: string; method: string; body: unknown }[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      sent.push({ url, method: init?.method ?? "GET", body });
      const payload = url === "/api/entities"
        ? listed
        : { path: body.path, id: "c", redirect: body.article
            ? { id: body.article, title: body.article === "eastland-id" ? "Eastland" : "Westland" }
            : null };
      return Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    });
    const onChanged = vi.fn();
    render(<Categories paths={continents} redirects={redirects} onChanged={onChanged} />);
    return { sent, onChanged };
  }

  test("offers the article sharing the category's title, and sends its id", async () => {
    const { sent, onChanged } = opening();
    await userEvent.click(screen.getByRole("button", { name: "open an article" }));
    const [which, opens] = screen.getAllByRole("combobox") as HTMLSelectElement[];
    await userEvent.selectOptions(which, "Locations / Eastland");
    await waitFor(() => expect(opens.value).toBe("eastland-id"));
    // Only articles World Anvil has can be opened.
    expect(Array.from(opens.options).map((o) => o.text))
      .toEqual(["(its own page)", "Westland", "Eastland"]);

    await userEvent.click(screen.getByRole("button", { name: "Set it" }));
    await waitFor(() => expect(screen.getByText("Locations / Eastland now opens Eastland."))
      .toBeDefined());
    const put = sent.find((s) => s.method === "PUT");
    expect(put).toEqual({ url: "/api/categories/redirect", method: "PUT",
                          body: { path: "Locations / Eastland", article: "eastland-id" } });
    expect(onChanged).toHaveBeenCalled();
  });

  test("shows what one opens already, and setting the same again offers nothing", async () => {
    opening({ "Locations / Eastland": { id: "eastland-id", title: "Eastland" } });
    await userEvent.click(screen.getByRole("button", { name: "open an article" }));
    const [which, opens] = screen.getAllByRole("combobox") as HTMLSelectElement[];
    expect(Array.from(which.options).map((o) => o.text))
      .toContain("Locations / Eastland → Eastland");
    await userEvent.selectOptions(which, "Locations / Eastland");
    await waitFor(() => expect(opens.value).toBe("eastland-id"));
    expect(screen.getByRole("button", { name: "Set it" })).toHaveProperty("disabled", true);
  });

  test("sending it back to its own page sends an empty article", async () => {
    const { sent } = opening({ "Locations / Eastland": { id: "eastland-id", title: "Eastland" } });
    await userEvent.click(screen.getByRole("button", { name: "open an article" }));
    const [which, opens] = screen.getAllByRole("combobox") as HTMLSelectElement[];
    await userEvent.selectOptions(which, "Locations / Eastland");
    await waitFor(() => expect(opens.value).toBe("eastland-id"));
    await userEvent.selectOptions(opens, "");
    await userEvent.click(screen.getByRole("button", { name: "Set it" }));
    await waitFor(() => expect(screen.getByText(/opens its own page again/)).toBeDefined());
    expect(sent.find((s) => s.method === "PUT")?.body)
      .toEqual({ path: "Locations / Eastland", article: "" });
  });
});

describe("reading them again", () => {
  test("says what was renamed on the site, and that the files followed", async () => {
    const sent: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      sent.push(url);
      return Promise.resolve(new Response(JSON.stringify({
        categories: 26,
        renamed: [{ from: "People / Westerra People", to: "People / Westerra (People)" }],
        added: [], gone: [],
        rewritten: [{ slug: "charles-vii", was: "People / Westerra People",
                      becomes: "People / Westerra (People)" }],
        commit: { committed: true, sha: "abc1234" },
      }), { status: 200 }));
    });
    const onChanged = vi.fn();
    render(<Categories paths={paths} onChanged={onChanged} />);
    await userEvent.click(screen.getByRole("button", { name: "read again" }));
    await waitFor(() =>
      expect(screen.getByText(/People \/ Westerra People is now People \/ Westerra \(People\)/))
        .toBeDefined());
    expect(screen.getByText(/1 file moved with it \(abc1234\)/)).toBeDefined();
    expect(sent).toEqual(["/api/categories/refresh"]);
    expect(onChanged).toHaveBeenCalled();
  });
});

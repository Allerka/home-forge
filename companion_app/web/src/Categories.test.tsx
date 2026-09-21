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

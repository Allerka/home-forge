import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Frontmatter from "./Frontmatter";
import type { Detail, LiveView } from "./api";

/**
 * The frontmatter keys a person owns, and the two that are pushed from here:
 * the category and the icon.
 *
 * The category is the one with a history. Changing it in the file changes where
 * the article list files it, and moving it on World Anvil is a second act —
 * which is the distinction this panel has to keep visible, because a value
 * saved locally and never sent is the state that looked finished and was not.
 */

const categories = {
  categories: [
    { id: "1", title: "Nations", path: "Locations / Nations", articles: 5 },
    { id: "2", title: "Regions", path: "Locations / Regions", articles: 12 },
  ],
  eras: ["post-fall", "pre-fall", "both"],
  statuses: ["canon", "draft", "stub"],
  editable: ["Locations / Nations"],
};

function detail(frontmatter: Record<string, string> = {}): Detail {
  return {
    entity: {
      slug: "norland",
      path: "meridia/nations/norland/canon.md",
      title: "Norland",
      template: "organization",
      status: "canon",
      wa_id: "wa-1",
      wa_state: "public",
      icon: "",
      folder: "meridia/nations",
      category: "Locations / Nations",
      words: 4000,
    },
    fields: [],
    sidebar: [],
    frontmatter: {
      entity: "norland",
      era: "post-fall",
      status: "canon",
      wa_category: "Locations / Nations",
      wa_template: "organization",
      wa_id: "wa-1",
      wa_state: "public",
      ...frontmatter,
    },
  };
}

function serving() {
  const state = { known: categories, stubborn: false };
  const sent: { url: string; method: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method) {
      sent.push({
        url,
        method: init.method,
        body: init.body ? JSON.parse(String(init.body)) : undefined,
      });
    }
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url === "/api/categories" && init?.method === "POST") {
      const { title, parent } = JSON.parse(String(init.body));
      return answer({ id: "new", title, path: parent ? `${parent} / ${title}` : title });
    }
    if (url.endsWith("/state")) {
      const wanted = JSON.parse(String(init!.body)).state;
      // "stubborn" stands in for World Anvil answering success and keeping
      // the old value, which it has done to other settings.
      const kept = state.stubborn ? "private" : wanted;
      return answer({ ...detail({ wa_state: kept }), state: kept, was: "private",
                      changed: kept !== "private", verified: kept === wanted,
                      commit: kept === wanted ? { committed: true, sha: "abc1234" } : null });
    }
    if (url === "/api/folders") {
      return answer({ folders: [], templates: ["organization", "person", "settlement"] });
    }
    if (url === "/api/categories/plan") {
      return answer({
        path: "Locations / Regions", id: "2", becomes: "Locations / Realms",
        moves: true, rewrites: [], descendants: [],
      });
    }
    if (url === "/api/categories/refresh") {
      // Regions was renamed on the site since the list was read.
      state.known = {
        ...categories,
        categories: [categories.categories[0],
                     { id: "2", title: "Realms", path: "Locations / Realms", articles: 12 }],
      };
      return answer({
        categories: 2, renamed: [{ from: "Locations / Regions", to: "Locations / Realms" }],
        added: [], gone: [], rewritten: [], commit: null,
      });
    }
    if (url === "/api/categories" && init?.method === "PATCH") {
      return answer({
        path: "Locations / Regions", id: "2", becomes: "Locations / Realms",
        moves: true, rewrites: [], descendants: [], renamed: true,
        rewritten: [], commit: null,
      });
    }
    if (url === "/api/categories") return answer(state.known);
    if (url === "/icons/icons.json") return answer([]);
    if (url.endsWith("/frontmatter")) {
      const values = init?.body ? JSON.parse(String(init.body)).values : {};
      if (values.type === "person") {
        const made = detail({ wa_template: "person", type: "person", wa_id: "" });
        made.entity.wa_id = null;
        made.entity.template = "person";
        return answer({ ...made, retemplated: {
          from: "organization", to: "person",
          moved: { from: "meridia/nations", to: "meridia/persons" } } });
      }
      return answer(detail());
    }
    return answer({ slug: "norland", tracked: true, local: "", moved: true });
  });
  return { fetcher, sent, state };
}

async function mounted(
  live: LiveView | null = null,
  frontmatter: Record<string, string> = {},
) {
  const served = serving();
  vi.stubGlobal("fetch", served.fetcher);
  const onLive = vi.fn();
  const onSaved = vi.fn();
  const onDirty = vi.fn();
  const onRefiled = vi.fn();
  render(
    <Frontmatter
      detail={detail(frontmatter)}
      live={live}
      onLive={onLive}
      onRefiled={onRefiled}
      onSaved={onSaved}
      onDirty={onDirty}
    />,
  );
  await waitFor(() =>
    expect(screen.getByRole("option", { name: "Locations / Regions" })).toBeDefined(),
  );
  return { ...served, onLive, onSaved, onDirty, onRefiled };
}

/** What a live reading looks like when the site agrees with the file. */
const agreeing: LiveView = {
  slug: "norland",
  category: {
    slug: "norland", tracked: true, local: "Locations / Nations",
    live: "Locations / Nations", differs: false, problem: null,
  },
  icon: { slug: "norland", tracked: true, local: "", live: "", differs: false },
} as unknown as LiveView;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("editing the keys a person owns", () => {
  test("nothing is offered for saving until something changes", async () => {
    await mounted();
    expect(screen.queryByRole("button", { name: "Save frontmatter" })).toBeNull();
  });

  test("a change offers a save and tells the page there is unsaved work", async () => {
    const { onDirty } = await mounted();
    await userEvent.selectOptions(screen.getByLabelText("status"), "draft");
    expect(screen.getByRole("button", { name: "Save frontmatter" })).toBeDefined();
    await waitFor(() => expect(onDirty).toHaveBeenCalledWith(true));
  });

  test("saving sends only the keys that were touched", async () => {
    const { sent, onSaved } = await mounted();
    await userEvent.selectOptions(screen.getByLabelText("status"), "stub");
    await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    const put = sent.find((s) => s.method === "PUT");
    expect(put?.body).toEqual({ values: { status: "stub" } });
  });

  test("saving makes the live reading stale, so it asks for another", async () => {
    const { onLive } = await mounted(agreeing);
    await userEvent.selectOptions(screen.getByLabelText("status"), "draft");
    await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
    await waitFor(() => expect(onLive).toHaveBeenCalled());
  });

  test("discarding puts the value back and clears the unsaved mark", async () => {
    const { onDirty } = await mounted();
    await userEvent.selectOptions(screen.getByLabelText("status"), "draft");
    await userEvent.click(screen.getByRole("button", { name: "discard" }));
    expect(screen.getByLabelText("status")).toHaveProperty("value", "canon");
    await waitFor(() => expect(onDirty).toHaveBeenLastCalledWith(false));
  });

  test("nations is out of the way until an entity needs it", async () => {
    await mounted();
    expect(screen.queryByLabelText(/nations/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "add nations" }));
    expect(screen.getByPlaceholderText("[norland, eastmarch]")).toBeDefined();
  });

  test("and is there from the start for the one entity that has it", async () => {
    await mounted(null, { nations: "[norland, eastmarch]" });
    expect(screen.getByPlaceholderText("[norland, eastmarch]")).toBeDefined();
    expect(screen.queryByRole("button", { name: "add nations" })).toBeNull();
  });

  test("the keys World Anvil owns are shown but not editable", async () => {
    await mounted();
    for (const key of ["wa_template", "wa_id", "entity"]) {
      expect(screen.getByText(`${key}:`)).toBeDefined();
    }
    expect(screen.queryByLabelText("wa_id")).toBeNull();
    // wa_state is the public/private switch now, showing the file's value
    // until the live reading arrives.
    expect(screen.getByRole("switch", { name: "public on World Anvil" })
      .getAttribute("aria-checked")).toBe("true");
  });
});

describe("the category, and where World Anvil thinks it is", () => {
  test("a filing both sides agree on says so quietly", async () => {
    await mounted(agreeing);
    expect(screen.getByText(/filed here on World Anvil/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Move it" })).toBeNull();
  });

  test("a filing the site disagrees with offers the move", async () => {
    await mounted({
      ...agreeing,
      category: { ...agreeing.category, live: "Locations / Regions", differs: true },
    } as LiveView);
    expect(screen.getByText(/World Anvil has it in Locations \/ Regions/)).toBeDefined();
    expect(screen.getByRole("button", { name: "Move it" })).toBeDefined();
  });

  test("an article filed nowhere on the site is named that way", async () => {
    await mounted({
      ...agreeing,
      category: { ...agreeing.category, live: "", differs: true },
    } as LiveView);
    expect(screen.getByText(/World Anvil has it in no category/)).toBeDefined();
  });

  test("moving it sends the category and reads the article again", async () => {
    const { sent, onLive } = await mounted({
      ...agreeing,
      category: { ...agreeing.category, live: "Locations / Regions", differs: true },
    } as LiveView);
    await userEvent.click(screen.getByRole("button", { name: "Move it" }));
    await waitFor(() => expect(onLive).toHaveBeenCalled());
    expect(sent.some((s) => s.url === "/api/entities/norland/category")).toBe(true);
  });

  test("a category World Anvil has no such path for is a problem, not a move", async () => {
    await mounted({
      ...agreeing,
      category: {
        ...agreeing.category,
        local: "Nowhere",
        differs: true,
        problem: "World Anvil has no category at 'Nowhere'",
      },
    } as LiveView);
    expect(screen.getByText(/no category at 'Nowhere'/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Move it" })).toBeNull();
  });

  test("an edited category has to be saved before it can be moved", async () => {
    await mounted(agreeing);
    await userEvent.selectOptions(
      screen.getByLabelText(/wa_category/),
      "Locations / Regions",
    );
    expect(screen.getByText(/save before moving it/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Move it" })).toBeNull();
  });

  test("an entity not on World Anvil is told plainly it is local only", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const local = detail({ wa_id: "" });
    local.entity.wa_id = null;
    render(
      <Frontmatter
        detail={local}
        live={null}
        onLive={() => {}}
        onRefiled={() => {}}
        onSaved={() => {}}
      />,
    );
    await waitFor(() =>
      expect(screen.getByText(/local only, not on World Anvil/)).toBeDefined(),
    );
  });

  test("a path no category matches is still offered, and marked", async () => {
    await mounted(agreeing, { wa_category: "Locations / Gone" });
    expect(
      screen.getByRole("option", {
        name: "Locations / Gone (not a category path on World Anvil)",
      }),
    ).toBeDefined();
    expect(screen.getByLabelText(/wa_category/))
      .toHaveProperty("value", "Locations / Gone");
  });

  /** Categories are made, renamed and moved on their own page, and the panel
   *  hears of it through `categoryChange` while it sits behind that page. */
  function renamed(served: ReturnType<typeof serving>) {
    served.state.known = {
      ...categories,
      categories: [categories.categories[0],
                   { id: "2", title: "Realms", path: "Locations / Realms", articles: 12 }],
    };
  }

  function told(change: { seq: number; from: string; to: string },
                frontmatter: Record<string, string> = {}) {
    return (
      <Frontmatter
        detail={detail(frontmatter)}
        live={agreeing}
        onLive={() => {}}
        onRefiled={() => {}}
        onSaved={() => {}}
        categoryChange={change}
      />
    );
  }

  test("a category made on the categories page reaches the list without a reload", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const { rerender } = render(told({ seq: 0, from: "", to: "" }));
    await screen.findByRole("option", { name: "Locations / Regions" });
    renamed(served);
    rerender(told({ seq: 1, from: "", to: "Locations / Realms" }));
    await screen.findByRole("option", { name: "Locations / Realms" });
  });

  test("the categories page is a link away", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const onManage = vi.fn();
    render(
      <Frontmatter detail={detail()} live={agreeing} onLive={() => {}}
        onRefiled={() => {}} onSaved={() => {}} onManageCategories={onManage} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "make, rename or move categories" }));
    expect(onManage).toHaveBeenCalled();
  });

  test("a rename carries an unsaved choice with it", async () => {
    // The file names Nations; Regions is picked and not yet saved, then
    // renamed. The rename rewrites files, and this choice is in none.
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const { rerender } = render(told({ seq: 0, from: "", to: "" }));
    await screen.findByRole("option", { name: "Locations / Regions" });
    await userEvent.selectOptions(screen.getByLabelText(/wa_category/), "Locations / Regions");
    renamed(served);
    rerender(told({ seq: 1, from: "Locations / Regions", to: "Locations / Realms" }));
    await waitFor(() =>
      expect(screen.getByLabelText(/wa_category/))
        .toHaveProperty("value", "Locations / Realms"));
  });

  test("a choice the site has since renamed is refused at Save, not written", async () => {
    const served = serving();
    vi.stubGlobal("fetch", served.fetcher);
    const { sent } = served;
    const { rerender } = render(told({ seq: 0, from: "", to: "" }));
    await screen.findByRole("option", { name: "Locations / Regions" });
    await userEvent.selectOptions(screen.getByLabelText(/wa_category/), "Locations / Regions");
    // Read again: Regions is Realms now, and the choice still says Regions.
    renamed(served);
    rerender(told({ seq: 1, from: "", to: "" }));
    await waitFor(() =>
      expect(screen.getByRole("option", { name: /Locations \/ Regions \(not a category path/ }))
        .toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
    expect(screen.getByText(/World Anvil has no category at Locations \/ Regions/)).toBeDefined();
    expect(sent.some((s) => s.url.endsWith("/frontmatter"))).toBe(false);
  });

  test("a path the file already names is not this save's to refuse", async () => {
    const { sent } = await mounted(agreeing, { wa_category: "Locations / Gone" });
    await userEvent.selectOptions(screen.getByLabelText(/^status/), "draft");
    await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
    await waitFor(() => expect(sent.some((s) => s.url.endsWith("/frontmatter"))).toBe(true));
  });

  describe("the template", () => {
    /**
     * `type` is where a person reaches to say what a thing is. It was a label
     * that moved nothing, and a separate picker below it went unnoticed:
     * Marlene was retyped several times and kept a Settlement's fields.
     */
    function localOnly() {
      const local = detail({ wa_id: "" });
      local.entity.wa_id = null;
      return local;
    }

    test("a type naming a template changes it on Save, before World Anvil", async () => {
      const served = serving();
      vi.stubGlobal("fetch", served.fetcher);
      const onSaved = vi.fn();
      const onRefiled = vi.fn();
      render(<Frontmatter detail={localOnly()} live={null} onLive={() => {}}
        onRefiled={onRefiled} onSaved={onSaved} />);
      expect(await screen.findByText(/changing it changes the fields, on Save/))
        .toBeDefined();
      await waitFor(() =>
        expect(screen.getByRole("option", { name: "person" })).toBeDefined());
      await userEvent.selectOptions(screen.getByLabelText(/^type/), "person");
      await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
      await waitFor(() => expect(onSaved).toHaveBeenCalled());
      expect(screen.getByText(/Now a person, with its fields, and moved from meridia\/nations to meridia\/persons/))
        .toBeDefined();
      expect(onRefiled).toHaveBeenCalled();
    });

    test("every template is in the list, with its own selected", async () => {
      const served = serving();
      vi.stubGlobal("fetch", served.fetcher);
      render(<Frontmatter detail={localOnly()} live={null}
        onLive={() => {}} onRefiled={() => {}} onSaved={() => {}} />);
      const type = screen.getByLabelText(/^type/) as HTMLSelectElement;
      await waitFor(() => expect(type.options.length).toBe(3));
      expect(type.value).toBe("organization");
    });

    test("once on World Anvil, type is read-only and says where the template is set", async () => {
      await mounted(agreeing);
      expect(screen.getByText(/fixed; the template is set on World Anvil/)).toBeDefined();
      expect(screen.queryByRole("textbox", { name: /^type/ })).toBeNull();
      expect(screen.queryByRole("combobox", { name: /^type/ })).toBeNull();
    });
  });

  describe("public or private", () => {
    const privately = { ...agreeing, state: "private" } as LiveView;

    test("a switch shows what World Anvil holds", async () => {
      await mounted(privately);
      const flip = screen.getByRole("switch", { name: "public on World Anvil" });
      expect(flip.getAttribute("aria-checked")).toBe("false");
      expect(screen.getByText("Private")).toBeDefined();
    });

    test("flipping it asks, sends the change, and says what came back", async () => {
      const asked = vi.fn((_m?: string) => true);
      vi.stubGlobal("confirm", asked);
      const { sent, onSaved, onLive } = await mounted(privately);
      await userEvent.click(screen.getByRole("switch", { name: "public on World Anvil" }));
      await waitFor(() =>
        expect(screen.getByText(/Now public and out of Draft on World Anvil \(abc1234\)/))
          .toBeDefined());
      expect(String(asked.mock.calls[0][0])).toMatch(/Make Norland public/);
      const put = sent.find((s) => s.url.endsWith("/state"));
      expect(put?.method).toBe("PUT");
      expect(put?.body).toEqual({ state: "public" });
      expect(onSaved).toHaveBeenCalled();
      expect(onLive).toHaveBeenCalled();
    });

    test("answering no sends nothing", async () => {
      vi.stubGlobal("confirm", () => false);
      const { sent } = await mounted(privately);
      await userEvent.click(screen.getByRole("switch", { name: "public on World Anvil" }));
      expect(sent.some((s) => s.url.endsWith("/state"))).toBe(false);
    });

    test("a change World Anvil did not keep is said, not passed off as done", async () => {
      vi.stubGlobal("confirm", () => true);
      const served = serving();
      served.state.stubborn = true;
      vi.stubGlobal("fetch", served.fetcher);
      render(<Frontmatter detail={detail()} live={privately} onLive={() => {}}
        onRefiled={() => {}} onSaved={() => {}} />);
      await userEvent.click(await screen.findByRole("switch", { name: "public on World Anvil" }));
      await waitFor(() =>
        expect(screen.getByText(/World Anvil kept it private; the change to public did not take/))
          .toBeDefined());
    });

    test("public but still a Draft says readers cannot see it, and offers to fix it", async () => {
      vi.stubGlobal("confirm", () => true);
      const drafted = { ...agreeing, state: "public", draft: true } as LiveView;
      const { sent } = await mounted(drafted);
      expect(screen.getByText(/Still a Draft, so readers cannot see it/)).toBeDefined();
      await userEvent.click(screen.getByRole("button", { name: "take it out of Draft" }));
      await waitFor(() => expect(sent.some((s) => s.url.endsWith("/state"))).toBe(true));
      expect(sent.find((s) => s.url.endsWith("/state"))?.body).toEqual({ state: "public" });
    });

    test("public and out of Draft says nothing more", async () => {
      await mounted({ ...agreeing, state: "public", draft: false } as LiveView);
      expect(screen.queryByText(/Still a Draft/)).toBeNull();
    });

    test("an article not on World Anvil has no switch", async () => {
      const served = serving();
      vi.stubGlobal("fetch", served.fetcher);
      const local = detail({ wa_id: "" });
      local.entity.wa_id = null;
      render(<Frontmatter detail={local} live={null} onLive={() => {}}
        onRefiled={() => {}} onSaved={() => {}} />);
      expect(screen.queryByRole("switch")).toBeNull();
      // What it goes out as instead, from the file, and changeable until then.
      const goes = await screen.findByLabelText("goes onto World Anvil as") as HTMLSelectElement;
      expect(goes.value).toBe("public");       // the file's wa_state, in this fixture
      expect((screen.getByRole("checkbox", { name: "as a Draft" }) as HTMLInputElement).checked)
        .toBe(true);
    });

    test("before it is created, how it goes is saved into the file", async () => {
      const served = serving();
      vi.stubGlobal("fetch", served.fetcher);
      const local = detail({ wa_id: "", wa_state: "private", wa_draft: "true" });
      local.entity.wa_id = null;
      render(<Frontmatter detail={local} live={null} onLive={() => {}}
        onRefiled={() => {}} onSaved={() => {}} />);
      await userEvent.selectOptions(
        await screen.findByLabelText("goes onto World Anvil as"), "public");
      await userEvent.click(screen.getByRole("checkbox", { name: "as a Draft" }));
      await userEvent.click(screen.getByRole("button", { name: "Save frontmatter" }));
      await waitFor(() =>
        expect(served.sent.find((s) => s.url.endsWith("/frontmatter"))?.body)
          .toEqual({ values: { wa_state: "public", wa_draft: "false" } }));
    });
  });
});

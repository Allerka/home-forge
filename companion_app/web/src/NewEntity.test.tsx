import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NewEntity from "./NewEntity";

/**
 * Starting an article. Local only: a file appears, and nothing reaches World
 * Anvil until somebody takes that step separately.
 *
 * The category is here because it was missing. An entity created into a folder
 * came out with no wa_category at all, so it sat outside the list's grouping
 * until it was filed by hand.
 */

const folders = {
  folders: [
    {
      folder: "meridia/nations", count: 5, template: "organization",
      category: "Locations / Nations", categoryShare: 1,
    },
    {
      folder: "meridia/persons", count: 56, template: "character",
      category: "Characters / Lineages", categoryShare: 0.8,
    },
    { folder: "meridia/vehicles", count: 0, template: null, category: "", categoryShare: 0 },
  ],
  templates: ["organization", "character", "species"],
};

const categories = {
  categories: [
    { id: "1", title: "Nations", path: "Locations / Nations", articles: 5 },
    { id: "2", title: "Lineages", path: "Characters / Lineages", articles: 56 },
    { id: "3", title: "Beasts", path: "Species / Beasts", articles: 9 },
  ],
  eras: ["post-fall"],
  statuses: ["canon"],
  editable: [],
};

function serving(onPost?: (body: unknown) => unknown) {
  const sent: { url: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    if (init?.method === "POST") sent.push({ url, body });
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url === "/api/folders") return answer(folders);
    if (url === "/api/categories") return answer(categories);
    if (url === "/api/entities" && init?.method === "POST") {
      const made = onPost?.(body);
      if (made instanceof Response) return Promise.resolve(made);
      return answer(made ?? { entity: { slug: "gravelmaw", title: "Gravelmaw" }, fields: [] });
    }
    return answer({});
  });
  return { fetcher, sent };
}

/** The form, with the folder list already in it. */
async function opened(onPost?: (body: unknown) => unknown) {
  const served = serving(onPost);
  vi.stubGlobal("fetch", served.fetcher);
  const onCreated = vi.fn();
  render(<NewEntity onCreated={onCreated} onClose={() => {}} />);
  await waitFor(() =>
    expect(screen.getByRole("option", { name: /meridia\/nations/ })).toBeDefined(),
  );
  return { ...served, onCreated };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  // The last choices are remembered, so one test's would be the next one's.
  window.localStorage.clear();
});

describe("what the folder suggests", () => {
  test("opens on the first folder that holds anything", async () => {
    await opened();
    expect(screen.getByLabelText("Folder")).toHaveProperty("value", "meridia/nations");
    expect(screen.getByLabelText("World Anvil template"))
      .toHaveProperty("value", "organization");
  });

  test("an empty folder is offered but is not the opening one", async () => {
    await opened();
    expect(screen.getByRole("option", { name: /meridia\/vehicles/ })).toBeDefined();
    expect(screen.getByLabelText("Folder")).not.toHaveProperty(
      "value",
      "meridia/vehicles",
    );
  });

  test("choosing another folder moves the template and the category with it", async () => {
    await opened();
    await userEvent.selectOptions(screen.getByLabelText("Folder"), "meridia/persons");
    expect(screen.getByLabelText("World Anvil template"))
      .toHaveProperty("value", "character");
    expect(screen.getByLabelText(/World Anvil category/))
      .toHaveProperty("value", "Characters / Lineages");
  });

  test("a folder with no settled category leaves it unfiled", async () => {
    await opened();
    await userEvent.selectOptions(screen.getByLabelText("Folder"), "meridia/vehicles");
    expect(screen.getByLabelText(/World Anvil category/)).toHaveProperty("value", "");
  });

  test("says whether all or only most of the folder agrees", async () => {
    await opened();
    expect(screen.getByText(/what all of nations is filed under/)).toBeDefined();
    await userEvent.selectOptions(screen.getByLabelText("Folder"), "meridia/persons");
    expect(screen.getByText(/what most of persons is filed under/)).toBeDefined();
  });

  test("and says nothing once the category has been chosen by hand", async () => {
    await opened();
    await userEvent.selectOptions(
      screen.getByLabelText(/World Anvil category/),
      "Species / Beasts",
    );
    expect(screen.queryByText(/is filed under/)).toBeNull();
  });
});

describe("creating the file", () => {
  test("sends the category along with the rest — the one that was missed", async () => {
    const { sent } = await opened();
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({
      title: "Gravelmaw",
      template: "organization",
      folder: "meridia/nations",
      era: "post-fall",
      category: "Locations / Nations",
      // How it goes onto World Anvil: a private Draft unless chosen otherwise,
      // which is how every article went before there was a choice.
      state: "private",
      draft: true,
    });
  });

  test("how it goes onto World Anvil can be chosen before it is made", async () => {
    const { sent } = await opened();
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.selectOptions(screen.getByLabelText("On World Anvil"), "public");
    await userEvent.click(screen.getByRole("checkbox", { name: /Draft/ }));
    expect(screen.getByText(/goes out public, not a Draft/)).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toMatchObject({ state: "public", draft: false });
  });

  test("an unfiled entity sends an empty category rather than leaving it out", async () => {
    const { sent } = await opened();
    await userEvent.selectOptions(screen.getByLabelText(/World Anvil category/), "");
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toHaveProperty("category", "");
  });

  test("shows the path the file will take before it is written", async () => {
    await opened();
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Shen-Dao of the Deep");
    expect(
      screen.getByText("meridia/nations/shen-dao-of-the-deep/canon.md"),
    ).toBeDefined();
  });

  test("an untitled entity cannot be created", async () => {
    await opened();
    expect(screen.getByRole("button", { name: "Create" })).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "   ");
    expect(screen.getByRole("button", { name: "Create" })).toHaveProperty("disabled", true);
  });

  test("hands the new article up rather than reloading the corpus", async () => {
    const { onCreated } = await opened();
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    expect(onCreated.mock.calls[0][0]).toHaveProperty("entity");
  });

  test("a refusal is shown in words, and the form stays up", async () => {
    await opened(
      () =>
        new Response(JSON.stringify({ detail: "meridia/nations/gravelmaw already exists" }), {
          status: 409,
        }),
    );
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(screen.getByText("meridia/nations/gravelmaw already exists")).toBeDefined(),
    );
    expect(screen.getByRole("button", { name: "Create" })).toHaveProperty("disabled", false);
  });
});

describe("what was chosen last time", () => {
  const field = (name: RegExp) => screen.getByRole("combobox", { name }) as HTMLSelectElement;

  async function makeOne(choose: () => Promise<void>) {
    const { onCreated } = await opened();
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await choose();
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    cleanup();
  }

  test("opens on the folder, category and settings the last one was made with", async () => {
    await makeOne(async () => {
      await userEvent.selectOptions(field(/Folder/), "meridia/persons");
      await userEvent.selectOptions(field(/category/), "Species / Beasts");
      await userEvent.selectOptions(field(/On World Anvil/), "public");
      await userEvent.click(screen.getByRole("checkbox", { name: /Draft/ }));
    });
    await opened();
    await waitFor(() => expect(field(/Folder/).value).toBe("meridia/persons"));
    expect(field(/category/).value).toBe("Species / Beasts");
    expect(field(/On World Anvil/).value).toBe("public");
    expect((screen.getByRole("checkbox", { name: /Draft/ }) as HTMLInputElement).checked)
      .toBe(false);
    expect(screen.getByText(/what you filed the last one here under/)).toBeDefined();
  });

  test("the category is remembered per folder, and another folder keeps its suggestion", async () => {
    await makeOne(async () => {
      await userEvent.selectOptions(field(/Folder/), "meridia/persons");
      await userEvent.selectOptions(field(/category/), "Species / Beasts");
    });
    await opened();
    await userEvent.selectOptions(field(/Folder/), "meridia/nations");
    expect(field(/category/).value).toBe("Locations / Nations");
    await userEvent.selectOptions(field(/Folder/), "meridia/persons");
    expect(field(/category/).value).toBe("Species / Beasts");
  });

  test("a remembered category the world no longer has falls back to the suggestion", async () => {
    window.localStorage.setItem("meridia.newEntity.last", JSON.stringify({
      folder: "meridia/persons", era: "post-fall", state: "private", draft: true,
      byFolder: { "meridia/persons": { template: "character", category: "People / Gone" } },
    }));
    await opened();
    await waitFor(() => expect(field(/Folder/).value).toBe("meridia/persons"));
    expect(field(/category/).value).toBe("Characters / Lineages");
  });

  test("nothing is remembered from a create that was refused", async () => {
    const { onCreated } = await opened(() =>
      new Response(JSON.stringify({ detail: "gravelmaw already exists" }), { status: 409 }));
    await userEvent.type(screen.getByPlaceholderText("The Green Plague"), "Gravelmaw");
    await userEvent.selectOptions(field(/On World Anvil/), "public");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(screen.getByText(/gravelmaw already exists/)).toBeDefined());
    expect(onCreated).not.toHaveBeenCalled();
    expect(window.localStorage.getItem("meridia.newEntity.last")).toBeNull();
  });
});

describe("when the corpus cannot be read at all", () => {
  test("says so instead of offering an empty folder list", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    render(<NewEntity onCreated={() => {}} onClose={() => {}} />);
    await waitFor(() =>
      expect(screen.getByText(/cannot reach its backend/)).toBeDefined(),
    );
  });
});

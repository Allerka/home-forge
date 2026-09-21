import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import EntityActions from "./EntityActions";
import type { Detail } from "./api";

/**
 * Renaming and deleting, both of them local.
 *
 * Deleting is the only thing in this tool that destroys work, so what it says
 * before it does has to be right: which files go, whether git has a copy of
 * them, and that the World Anvil article is left alone. This tool never issues
 * DELETE against the API, and a published entity removed here goes on being
 * published.
 */

const detail: Detail = {
  entity: {
    slug: "norland",
    path: "meridia/nations/norland/canon.md",
    title: "Norland",
    template: "organization",
    status: "canon",
    wa_id: "wa-1",
    wa_state: "public",
    folder: "meridia/nations",
    category: "Locations / Nations",
    words: 4000,
    uncommitted: false,
  },
  fields: [],
  sidebar: [],
  frontmatter: {},
};

const risk = {
  slug: "norland",
  title: "Norland",
  folder: "meridia/nations/norland",
  files: ["canon.md", "wa-article.bbcode"],
  words: 4200,
  wa_id: "wa-1" as string | null,
  uncommitted: [] as string[],
};

function serving(over: Partial<typeof risk> = {}) {
  const sent: string[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    sent.push(`${init?.method ?? "GET"} ${url}`);
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (init?.method === "PATCH") return answer(detail);
    if (init?.method === "DELETE") return answer({ ...risk, ...over, removed: true });
    return answer({ ...risk, ...over });
  });
  return { fetcher, sent };
}

function mounted(over: Partial<typeof risk> = {}, mayLeave = () => true) {
  const served = serving(over);
  vi.stubGlobal("fetch", served.fetcher);
  const onRenamed = vi.fn();
  const onRemoved = vi.fn();
  render(
    <EntityActions
      detail={detail}
      onRenamed={onRenamed}
      onRemoved={onRemoved}
      mayLeave={mayLeave}
    />,
  );
  return { ...served, onRenamed, onRemoved };
}

/** Open the delete box and wait for what it would cost. */
async function deleting(over: Partial<typeof risk> = {}) {
  const state = mounted(over);
  await userEvent.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(screen.getByText(/Removes/)).toBeDefined());
  return state;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("unsaved work", () => {
  test("neither box opens over the top of it", async () => {
    const mayLeave = vi.fn(() => false);
    mounted({}, mayLeave);
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    expect(screen.queryByText(/Folder name/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.queryByText(/to confirm/)).toBeNull();
    expect(mayLeave).toHaveBeenCalledTimes(2);
  });
});

describe("renaming", () => {
  test("opens on what the entity is called now", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    expect(screen.getByLabelText("Title")).toHaveProperty("value", "Norland");
    expect(screen.getByLabelText("Folder name")).toHaveProperty("value", "norland");
  });

  test("sends both halves and hands back the article under its new name", async () => {
    const { sent, onRenamed } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    await userEvent.clear(screen.getByLabelText("Title"));
    await userEvent.type(screen.getByLabelText("Title"), "Norland Reborn");
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    await waitFor(() => expect(onRenamed).toHaveBeenCalled());
    expect(sent).toContain("PATCH /api/entities/norland");
  });

  test("an empty name is not a rename", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    await userEvent.clear(screen.getByLabelText("Folder name"));
    expect(screen.getByRole("button", { name: "Rename" }))
      .toHaveProperty("disabled", true);
  });

  test("says the World Anvil title is not what is being changed", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "Rename" }));
    expect(screen.getByText(/keeps the title it has there/)).toBeDefined();
  });
});

describe("deleting", () => {
  test("names the files and the words before anything happens", async () => {
    const { sent } = await deleting();
    expect(screen.getByText(/canon.md, wa-article.bbcode/)).toBeDefined();
    expect(screen.getByText(/about 4200 words/)).toBeDefined();
    expect(sent.every((s) => s.startsWith("GET"))).toBe(true);
  });

  test("will not go until the slug is typed out", async () => {
    await deleting();
    const go = () => screen.getByRole("button", { name: "Delete" });
    expect(go()).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByRole("textbox"), "doram");
    expect(go()).toHaveProperty("disabled", true);
    await userEvent.type(screen.getByRole("textbox"), "or");
    expect(go()).toHaveProperty("disabled", false);
  });

  test("work git has a copy of is called recoverable", async () => {
    await deleting();
    expect(screen.getByText(/recoverable with/)).toBeDefined();
    expect(screen.queryByText(/Not saved in git/)).toBeNull();
  });

  test("work git has no copy of is called what it is", async () => {
    await deleting({ uncommitted: ["canon.md"] });
    expect(screen.getByText(/Not saved in git/)).toBeDefined();
    expect(screen.getByText(/cannot be undone/)).toBeDefined();
  });

  test("a published entity is told the article stays up", async () => {
    await deleting();
    expect(screen.getByText(/stays published/)).toBeDefined();
  });

  test("and a local one is not told anything about World Anvil", async () => {
    await deleting({ wa_id: null });
    expect(screen.queryByText(/stays published/)).toBeNull();
  });

  test("goes through once the slug matches, and says so upward", async () => {
    const { sent, onRemoved } = await deleting();
    await userEvent.type(screen.getByRole("textbox"), "norland");
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(onRemoved).toHaveBeenCalled());
    expect(sent).toContain("DELETE /api/entities/norland");
  });

  test("cancelling sends nothing", async () => {
    const { sent, onRemoved } = await deleting();
    await userEvent.type(screen.getByRole("textbox"), "norland");
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(sent.some((s) => s.startsWith("DELETE"))).toBe(false);
    expect(onRemoved).not.toHaveBeenCalled();
  });

  test("a refusal leaves the box up rather than closing on a failure", async () => {
    mounted();
    vi.stubGlobal("fetch", (_url: string, init?: RequestInit) =>
      init?.method === "DELETE"
        ? Promise.resolve(
            new Response(JSON.stringify({ detail: "the folder is not empty" }), {
              status: 409,
            }),
          )
        : Promise.resolve(new Response(JSON.stringify(risk), { status: 200 })),
    );
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.getByText(/Removes/)).toBeDefined());
    await userEvent.type(screen.getByRole("textbox"), "norland");
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() =>
      expect(screen.getByText("the folder is not empty")).toBeDefined(),
    );
    expect(screen.getByRole("textbox")).toBeDefined();
  });
});

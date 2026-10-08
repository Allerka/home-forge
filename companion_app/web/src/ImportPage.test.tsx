import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ImportPage from "./ImportPage";
import type { ImportableArticle } from "./api";

/**
 * Articles made on World Anvil with no file here, and bringing one in.
 *
 * The suggested folder and era are what the backend proposes, and both can be
 * changed before the article comes in. A title the corpus already has is
 * marked, since it is usually a second copy left on the site.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function article(over: Partial<ImportableArticle>): ImportableArticle {
  return {
    id: "a1", title: "Android", template: "species", known: true,
    category: "Legacy of Meridia / Species", state: "public", prose: 420,
    url: null, sameTitle: null, onboarding: false,
    folder: "starverse/species", era: "pre-fall", ...over,
  };
}

function backend(articles: ImportableArticle[]) {
  const sent: unknown[] = [];
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)));
      return new Response(JSON.stringify({
        slug: "android", failed: [], unpulled: [], commit: { committed: true },
      }), { status: 200 });
    }
    return new Response(JSON.stringify({
      articles, folders: ["meridia/persons", "meridia/species"],
      eras: ["pre-fall", "post-fall", "both"], templates: ["species"],
    }), { status: 200 });
  });
  return { fetcher, sent };
}

test("lists what the site has and the corpus does not, with where each would go", async () => {
  const { fetcher } = backend([
    article({}),
    article({ id: "a2", title: "Sophie Brennock", template: "person", prose: 0,
              sameTitle: "sophie-brennock", folder: "meridia/persons", era: "post-fall" }),
    article({ id: "a3", title: "Welcome", template: "article", onboarding: true,
              known: false, folder: "" }),
  ]);
  vi.stubGlobal("fetch", fetcher);
  render(<ImportPage onClose={() => {}} onImported={() => {}} />);

  await screen.findByText("Android");
  expect((screen.getByLabelText("folder for Android") as HTMLInputElement).value)
    .toBe("starverse/species");
  expect((screen.getByLabelText("era for Android") as HTMLSelectElement).value).toBe("pre-fall");
  // A folder the corpus does not have yet is said to be new.
  expect(screen.getByText("a new folder")).toBeTruthy();
  expect(screen.getByText(/already has sophie-brennock/)).toBeTruthy();
  // World Anvil's own onboarding articles stay out of the way.
  expect(screen.queryByText("Welcome")).toBeNull();
});

test("brings one in with the folder and era chosen", async () => {
  const { fetcher, sent } = backend([article({})]);
  vi.stubGlobal("fetch", fetcher);
  const imported = vi.fn();
  render(<ImportPage onClose={() => {}} onImported={imported} />);

  const row = (await screen.findByText("Android")).closest("tr")!;
  await userEvent.selectOptions(within(row).getByLabelText("era for Android"), "both");
  await userEvent.click(within(row).getByRole("button", { name: "Bring in" }));

  await waitFor(() => expect(imported).toHaveBeenCalledWith("android"));
  expect(sent).toEqual([{ id: "a1", folder: "starverse/species", era: "both" }]);
  expect(screen.getByText(/Brought Android into starverse\/species\/android/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Bring in" })).toBeNull();
});

import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AutoLink from "./AutoLink";
import type { LinkProposal, LinkTarget } from "./api";

/**
 * Linking across the whole article at once. The backend finds the names and
 * puts the accepted links in; this is the part that asks.
 */

const art = (title: string, kind: string, n: number): LinkTarget => ({
  title, kind, target: `${kind}:00000000-0000-0000-0000-${String(n).padStart(12, "0")}`,
});
const EASTMARCH = art("Eastmarch", "organization", 3);
const NORLAND = art("Norland", "organization", 1);
const FOUNDER = art("Norland", "person", 2);

function proposal(id: string, matched: string, target: LinkTarget | null,
                  over: Partial<LinkProposal> = {}): LinkProposal {
  return {
    id, field: "History", start: Number(id), end: Number(id) + matched.length, matched,
    target, choices: [], before: "In those days ", after: " grew strong.", repeat: false,
    ...over,
  };
}

function serving(proposals: { first: LinkProposal[]; every: LinkProposal[] }) {
  const asked: { url: string; body: any }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    asked.push({ url, body });
    const answer = (payload: unknown) =>
      Promise.resolve(new Response(JSON.stringify(payload), { status: 200 }));
    if (url.endsWith("/links")) {
      return answer({ proposals: body.every ? proposals.every : proposals.first });
    }
    if (url.endsWith("/links/apply")) return answer({ fields: { History: "linked text" } });
    return answer({});
  });
  vi.stubGlobal("fetch", fetcher);
  return asked;
}

function opened() {
  const onApply = vi.fn();
  render(
    <AutoLink
      slug="rivermouth"
      fields={[["History", "Eastmarch and Norland. Eastmarch again."], ["Footnotes", "x"]]}
      onApply={onApply}
      onClose={() => {}}
    />,
  );
  return onApply;
}

const applied = (asked: { url: string; body: any }[]) =>
  asked.find((a) => a.url.endsWith("/links/apply"))?.body;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("finding links across the article", () => {
  test("the first mention of each is the default, and all of them come ticked", async () => {
    const asked = serving({ first: [proposal("0", "Eastmarch", EASTMARCH)], every: [] });
    const onApply = opened();
    await screen.findByText("Eastmarch", { selector: "mark" });
    expect(asked[0].body).toEqual({
      fields: { History: "Eastmarch and Norland. Eastmarch again.", Footnotes: "x" },
      every: false,
    });
    expect((screen.getByRole("checkbox", { name: "link Eastmarch in History" }) as HTMLInputElement)
      .checked).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Add 1 link" }));
    await waitFor(() => expect(onApply).toHaveBeenCalledWith({ History: "linked text" }));
    expect(applied(asked).accepted[0].target).toEqual(EASTMARCH);
    expect(screen.getByText(/Added 1 link to the text. Save to keep them/)).toBeDefined();
  });

  test("a name that could mean several waits for a choice, then goes where chosen", async () => {
    const asked = serving({
      first: [proposal("12", "Norland", null, { choices: [NORLAND, FOUNDER] })],
      every: [],
    });
    opened();
    const box = await screen.findByRole("checkbox", { name: "link Norland in History" });
    expect((box as HTMLInputElement).disabled).toBe(true);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "which Norland" }),
      FOUNDER.target);
    expect((box as HTMLInputElement).checked).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Add 1 link" }));
    await waitFor(() => expect(applied(asked)).toBeDefined());
    expect(applied(asked).accepted[0].target).toEqual(FOUNDER);
  });

  test("two choices of one title and template are told apart by their folders", async () => {
    const SISTER = { ...art("Felicia", "person", 4), folder: "felicia-person" };
    const GRANDDAUGHTER = { ...art("Felicia", "person", 5), folder: "felicia" };
    serving({
      first: [proposal("7", "Felicia", null, { choices: [SISTER, GRANDDAUGHTER] })],
      every: [],
    });
    opened();
    const which = await screen.findByRole("combobox", { name: "which Felicia" });
    const offered = [...which.querySelectorAll("option")].map((o) => o.textContent);
    expect(offered).toEqual(
      ["which one?", "Felicia (person, felicia-person)", "Felicia (person, felicia)"]);
  });

  test("a folder is shown only where the title and template are not enough", async () => {
    serving({
      first: [proposal("12", "Norland", null, {
        choices: [{ ...NORLAND, folder: "norland" }, { ...FOUNDER, folder: "norland-person" }],
      })],
      every: [],
    });
    opened();
    const which = await screen.findByRole("combobox", { name: "which Norland" });
    expect([...which.querySelectorAll("option")].map((o) => o.textContent))
      .toEqual(["which one?", "Norland (organization)", "Norland (person)"]);
  });

  test("every mention is there, said to be against the house rule", async () => {
    const asked = serving({
      first: [],
      every: [proposal("0", "Eastmarch", EASTMARCH),
              proposal("21", "Eastmarch", EASTMARCH, { repeat: true })],
    });
    opened();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "which mentions" }),
      "every");
    await screen.findByText(/against the house rule of one link per article/);
    expect(asked.at(-1)!.body.every).toBe(true);
    expect(screen.getAllByText("repeat")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Add 2 links" })).toBeDefined();
  });

  test("none unticks them all, and all ticks them again", async () => {
    serving({ first: [proposal("0", "Eastmarch", EASTMARCH), proposal("12", "Norland", NORLAND)],
              every: [] });
    opened();
    await screen.findByRole("button", { name: "Add 2 links" });
    await userEvent.click(screen.getByRole("button", { name: "none" }));
    expect((screen.getByRole("button", { name: "Add 0 links" }) as HTMLButtonElement)
      .disabled).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "all" }));
    expect(screen.getByRole("button", { name: "Add 2 links" })).toBeDefined();
  });
});

describe("one by one", () => {
  const every = [
    proposal("0", "Eastmarch", EASTMARCH),
    proposal("12", "Norland", NORLAND),
    proposal("21", "Eastmarch", EASTMARCH, { repeat: true }),
  ];

  async function reviewing() {
    const asked = serving({ first: [], every });
    opened();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "which mentions" }),
      "review");
    await screen.findByText(/1 of 3/);
    return asked;
  }

  test("linking an article passes over its later mentions", async () => {
    const asked = await reviewing();
    await userEvent.click(screen.getByRole("button", { name: "Link" }));     // Eastmarch
    await userEvent.click(screen.getByRole("button", { name: "Link" }));     // Norland
    expect(screen.getByText("Gone through every mention.")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Add 2 links" }));
    await waitFor(() => expect(applied(asked)).toBeDefined());
    expect(applied(asked).accepted.map((p: LinkProposal) => p.id)).toEqual(["0", "12"]);
  });

  test("skipping the first mention offers the next one instead", async () => {
    const asked = await reviewing();
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));     // Eastmarch, first
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));     // Norland
    expect(screen.getByText(/3 of 3 · History · a later mention/)).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Link" }));     // Eastmarch, later
    await userEvent.click(screen.getByRole("button", { name: "Add 1 link" }));
    await waitFor(() => expect(applied(asked)).toBeDefined());
    expect(applied(asked).accepted.map((p: LinkProposal) => p.id)).toEqual(["21"]);
  });
});

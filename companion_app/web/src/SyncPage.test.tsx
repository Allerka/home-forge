import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SyncPage from "./SyncPage";
import type { SyncReport } from "./api";

/**
 * Every difference with a side to pick. Nothing is settled until each
 * difference in an article has one, and what is sent is exactly what was
 * picked, keyed by the site's date the scan saw.
 */

function report(): SyncReport {
  return {
    takenAt: new Date().toISOString(),
    tracked: 2, considered: 2, agreeing: 1,
    articles: [{
      slug: "eastland", title: "Eastland", template: "location", wa_id: "w1", url: null,
      updateDate: "2026-10-19 10:00:00", uncommitted: false, notes: [], conflict: null,
      items: [
        { id: "field:history", kind: "section", label: "History", key: "history",
          file: "The file's history.", site: "The site's history.",
          sides: { file: "", site: "" }, only: null, leavable: false },
        { id: "field:flora", kind: "section", label: "Flora & Fauna", key: "flora",
          file: null, site: "Monsters came to the dunes.",
          sides: { file: "", site: "" }, only: null, leavable: true },
        { id: "panel", kind: "panel", label: "Sidebar rows", file: "rows", site: "",
          sides: { file: "", site: "composed from the file" }, only: "file", leavable: false },
      ],
    }],
    unreadable: [], gone: [], untracked: [], uncreated: [],
    categories: { renamed: [], refiled: 0, error: "" },
  };
}

function backend() {
  const posted: unknown[] = [];
  const job = { id: "sync-1", kind: "sync", running: false, stopping: false, stopped: false,
    done: 2, total: 2, now: "", result: report(), error: "", startedAt: "", finishedAt: "x" };
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    if (url === "/api/publish/job" && init?.method === "POST") {
      posted.push(JSON.parse(String(init.body)));
      return Promise.resolve(new Response(JSON.stringify(
        { ...job, id: "settle-1", kind: "settle", running: true, result: null })));
    }
    return Promise.resolve(new Response(JSON.stringify(job)));
  });
  return { fetcher, posted };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the sync page", () => {
  test("shows both versions, and a field the file has no heading for", async () => {
    vi.stubGlobal("fetch", backend().fetcher);
    render(<SyncPage onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    expect(await screen.findByText("The file's history.")).toBeTruthy();
    expect(screen.getByText("The site's history.")).toBeTruthy();
    expect(screen.getByText("no heading in the file")).toBeTruthy();
    // The panel has one side only, and it is shown taken.
    expect(screen.getByText("composed from the file")).toBeTruthy();
  });

  test("settles only once every difference in the article has a side", async () => {
    const { fetcher, posted } = backend();
    vi.stubGlobal("fetch", fetcher);
    vi.stubGlobal("confirm", () => true);
    render(<SyncPage onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    await screen.findByText("The file's history.");
    const settle = screen.getByRole("button", { name: "Settle 0" });
    expect((settle as HTMLButtonElement).disabled).toBe(true);

    await userEvent.click(screen.getByText("The site's history.").closest("button")!);
    expect(screen.getByRole("button", { name: "Settle 0" })).toBeTruthy();
    await userEvent.click(screen.getByText("no heading in the file").closest("button")!);
    await userEvent.click(screen.getByRole("button", { name: "Settle 1" }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toEqual({
      kind: "settle",
      decisions: [{
        slug: "eastland", updateDate: "2026-10-19 10:00:00",
        choices: { "field:history": "site", "field:flora": "file", panel: "file" },
      }],
    });
  });

  test("a pick clicked again is taken back, the panel's included", async () => {
    vi.stubGlobal("fetch", backend().fetcher);
    render(<SyncPage onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    await screen.findByText("The file's history.");
    const site = screen.getByText("The site's history.").closest("button")!;
    await userEvent.click(site);
    expect(site.getAttribute("aria-pressed")).toBe("true");
    await userEvent.click(site);
    expect(site.getAttribute("aria-pressed")).toBe("false");

    const panel = screen.getByText("rows").closest("button")!;
    expect(panel.getAttribute("aria-pressed")).toBe("true");
    await userEvent.click(panel);
    expect(panel.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByText(/3 undecided/)).toBeTruthy();
  });

  test("a field the file has no heading for can be left as it is", async () => {
    const { fetcher, posted } = backend();
    vi.stubGlobal("fetch", fetcher);
    vi.stubGlobal("confirm", () => true);
    render(<SyncPage onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    await screen.findByText("The file's history.");
    // Offered only where a push leaves the field alone.
    expect(screen.getAllByRole("button", { name: "Leave both as they are" })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Leave both as they are" }));
    await userEvent.click(screen.getByText("The file's history.").closest("button")!);
    await userEvent.click(screen.getByRole("button", { name: "Settle 1" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect((posted[0] as { decisions: { choices: object }[] }).decisions[0].choices).toEqual(
      { "field:history": "file", "field:flora": "leave", panel: "file" });
  });

  test("picks a side for everything shown at once", async () => {
    const { fetcher, posted } = backend();
    vi.stubGlobal("fetch", fetcher);
    vi.stubGlobal("confirm", () => true);
    render(<SyncPage onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    await screen.findByText("The file's history.");
    await userEvent.click(screen.getByRole("button", { name: /Take World Anvil's for all shown/ }));
    await userEvent.click(screen.getByRole("button", { name: "Settle 1" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    // The panel cannot take the site's side, so it keeps its only one.
    expect((posted[0] as { decisions: { choices: object }[] }).decisions[0].choices).toEqual(
      { "field:history": "site", "field:flora": "site", panel: "file" });
  });

  test("its second tab lists what has no file, and the scan is still there after", async () => {
    const { fetcher } = backend();
    const answer = fetcher.getMockImplementation()!;
    fetcher.mockImplementation((url: string, init?: RequestInit) => url === "/api/import"
      ? Promise.resolve(new Response(JSON.stringify({
          articles: [{ id: "a1", title: "Android", template: "species", category: "",
            state: "public", prose: 10, url: "", folder: "starverse/species",
            era: "pre-fall", known: true, onboarding: false, sameTitle: "" }],
          folders: ["starverse/species"], eras: ["pre-fall"], templates: ["species"],
        })))
      : answer(url, init));
    vi.stubGlobal("fetch", fetcher);
    const picked: string[] = [];
    const { rerender } = render(<SyncPage tab="differences" onTab={(t) => picked.push(t)}
      onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    await screen.findByText("The file's history.");
    await userEvent.click(screen.getByRole("tab", { name: "Only on World Anvil" }));
    expect(picked).toEqual(["import"]);

    rerender(<SyncPage tab="import" onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    expect(await screen.findByText("Android")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Scan again" })).toBeNull();

    rerender(<SyncPage tab="differences" onOpen={() => {}} onClose={() => {}} onSettled={() => {}} />);
    expect(screen.getByText("The file's history.")).toBeTruthy();
    expect(screen.queryByText("Android")).toBeNull();
  });
});

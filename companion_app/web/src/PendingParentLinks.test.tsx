import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PendingParentLinks from "./PendingParentLinks";
import type { PendingParent, PublishJob } from "./api";

/**
 * Parent links a lineage queued before its articles reached World Anvil.
 *
 * The section says how many can go now and how many wait on articles, starts
 * the job with one press, and lists any link it left alone.
 */

function row(over: Partial<PendingParent> = {}): PendingParent {
  return {
    slug: "thibault-i", title: "Thibault I", key: "parentBiological1",
    parent: "charles-i", parentTitle: "Charles I", state: "ready", ...over,
  };
}

function serving(rows: PendingParent[]) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({
    rows,
    ready: rows.filter((r) => r.state === "ready").length,
    waiting: rows.filter((r) => r.state === "waiting").length,
    missing: rows.filter((r) => r.state === "missing").length,
  }), { status: 200 }))));
}

function finished(result: unknown): PublishJob {
  return {
    id: "parents-1", kind: "parents", running: false, stopping: false, stopped: false,
    done: 2, total: 2, now: "", result: result as PublishJob["result"], error: "",
    startedAt: "", finishedAt: "",
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("queued parent links", () => {
  test("say how many can be set now and how many wait", async () => {
    serving([row(), row({ slug: "renoir-ii", state: "waiting" })]);
    render(<PendingParentLinks job={null} busy={false} onStart={() => {}} />);
    expect(await screen.findByText(/2 parent links queued/)).toBeTruthy();
    expect(screen.getByText(/1 wait until their articles are on World Anvil/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Set 1 parent link" })).toBeTruthy();
  });

  test("start the job with one press", async () => {
    serving([row()]);
    const onStart = vi.fn();
    render(<PendingParentLinks job={null} busy={false} onStart={onStart} />);
    await userEvent.click(await screen.findByRole("button", { name: "Set 1 parent link" }));
    expect(onStart).toHaveBeenCalledOnce();
  });

  test("cannot be started while nothing is ready", async () => {
    serving([row({ state: "waiting" })]);
    render(<PendingParentLinks job={null} busy={false} onStart={() => {}} />);
    const button = await screen.findByRole("button", { name: "Set 0 parent links" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  test("list a link left alone, and why", async () => {
    serving([row({ slug: "olivier-i", title: "Olivier I" })]);
    const job = finished({
      set: [row()], already: [],
      conflicts: [{ ...row({ slug: "olivier-i", title: "Olivier I" }),
                    reason: "parentBiological1 already names another article" }],
      failed: [],
    });
    render(<PendingParentLinks job={job} busy={false} onStart={() => {}} />);
    expect(await screen.findByText(/^Set 1.?$/)).toBeTruthy();
    expect(screen.getByText(/already names another article/)).toBeTruthy();
  });

  test("show nothing when the queue is empty", async () => {
    serving([]);
    const { container } = render(<PendingParentLinks job={null} busy={false} onStart={() => {}} />);
    await new Promise((r) => setTimeout(r, 0));
    expect(container.textContent).toBe("");
  });
});

import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import CommitChanges from "./CommitChanges";

/**
 * Committing what was saved in offline mode.
 *
 * Offline, the app never publishes, so it never commits, and a deploy carries
 * commits alone. Without this the work would sit on the desktop until somebody
 * remembered git. What goes into the commit is what the person left ticked,
 * named by path, so nothing else in the tree is swept in.
 */

const NORLAND = {
  path: "meridia/nations/norland/canon.md", state: "modified", title: "Norland",
};
const COPY = {
  path: "meridia/nations/norland/wa-article.bbcode", state: "modified", title: "Norland",
};
const TODO = { path: "meridia/_working/todo.md", state: "modified", title: "To-do list" };

function changes(files: unknown[], message = "Offline edits: Norland and To-do list") {
  return { offline: true, files, message };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function answering(first: unknown, commit?: unknown, status = 200) {
  const sent: { url: string; body: unknown }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const reply = (body: unknown, code = 200) =>
      Promise.resolve(new Response(JSON.stringify(body), { status: code }));
    if (url === "/api/changes") return reply(first);
    sent.push({ url, body: JSON.parse(String(init?.body)) });
    return reply(commit, status);
  });
  vi.stubGlobal("fetch", fetcher);
  return sent;
}

describe("committing offline work", () => {
  test("lists every changed file, ticked, with a message naming them", async () => {
    answering(changes([NORLAND, COPY, TODO]));
    render(<CommitChanges onClose={() => {}} onCommitted={() => {}} />);
    await waitFor(() => expect(screen.getByText(NORLAND.path)).toBeDefined());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes).toHaveLength(3);
    expect(boxes.every((b) => b.checked)).toBe(true);
    expect((screen.getByRole("textbox") as HTMLInputElement).value)
      .toBe("Offline edits: Norland and To-do list");
    expect(screen.getByRole("button", { name: "Commit 3 files" })).toBeDefined();
  });

  test("commits only what is left ticked, by path", async () => {
    const onCommitted = vi.fn();
    const sent = answering(changes([NORLAND, COPY, TODO]), {
      committed: true, sha: "abc1234", subject: "Norland, offline",
      left: changes([TODO], "Offline edits: To-do list"),
    });
    render(<CommitChanges onClose={() => {}} onCommitted={onCommitted} />);
    await waitFor(() => expect(screen.getByText(TODO.path)).toBeDefined());

    const user = userEvent.setup();
    await user.click(screen.getAllByRole("checkbox")[2]);
    const message = screen.getByRole("textbox");
    await user.clear(message);
    await user.type(message, "Norland, offline");
    await user.click(screen.getByRole("button", { name: "Commit 2 files" }));

    await waitFor(() => expect(screen.getByText(/Committed abc1234/)).toBeDefined());
    expect(sent).toEqual([{
      url: "/api/changes/commit",
      body: { paths: [NORLAND.path, COPY.path], message: "Norland, offline" },
    }]);
    expect(onCommitted).toHaveBeenCalled();
    // What was left is offered next, on its own.
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  });

  test("says so when there is nothing to commit", async () => {
    answering(changes([], ""));
    render(<CommitChanges onClose={() => {}} onCommitted={() => {}} />);
    await waitFor(() => expect(screen.getByText(/Nothing to commit/)).toBeDefined());
    expect(screen.queryByRole("button", { name: /^Commit/ })).toBeNull();
  });

  test("shows the backend's refusal in its own words", async () => {
    answering(changes([NORLAND]), {
      detail: "Committing from the page is for offline mode.",
    }, 409);
    render(<CommitChanges onClose={() => {}} onCommitted={() => {}} />);
    await waitFor(() => expect(screen.getByText(NORLAND.path)).toBeDefined());
    await userEvent.setup().click(screen.getByRole("button", { name: "Commit 1 file" }));
    await waitFor(() =>
      expect(screen.getByText("Committing from the page is for offline mode.")).toBeDefined(),
    );
  });
});

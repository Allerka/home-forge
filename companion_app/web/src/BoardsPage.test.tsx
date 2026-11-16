import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import BoardsPage from "./BoardsPage";
import type { BoardPost, WorldBoards } from "./api";

/**
 * The world's discussion boards: threads with their replies under each board,
 * a character's post listed apart since its thread cannot be read, and a form
 * to start a thread or reply, as oneself or as a character.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  // What has been seen is remembered, so one test's marking is cleared.
  window.localStorage.clear();
});

function post(over: Partial<BoardPost>): BoardPost {
  return { id: "p1", title: "", contents: "", ooc: "", dice: null, instructions: "",
           by: "Allerka", byType: "user", image: "", when: "2026-11-16 18:27:31",
           board: "", parent: "", placed: true, pinned: false, locked: false, ...over };
}

const FOUND: WorldBoards = {
  boards: [{
    id: "b1", title: "General Discussion", description: "Anything Starverse.",
    type: "thread", parent: "", state: "public",
    threads: [{
      ...post({ id: "t1", title: "Test post", contents: "Blah blah blah!", board: "b1" }),
      replies: [post({ id: "r1", contents: "Follow-up comments!", ooc: "A secret.",
                       parent: "t1", when: "2026-11-16 18:28:16" })],
    }],
  }],
  unplaced: [post({ id: "u1", contents: "**Bold**", by: "Bethany Fennick",
                    byType: "person", placed: false, when: "2026-11-16 18:32:04" })],
  unread: [],
  people: [{ id: "c1", title: "Bethany Fennick" }],
};

function backend() {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      sent.push(body);
      const person = body.asPerson ? "Bethany Fennick" : "Allerka";
      return new Response(JSON.stringify({
        post: post({ id: "n1", contents: body.contents, by: person,
                     byType: body.asPerson ? "person" : "user" }),
        note: body.asPerson ? "Where it landed is not confirmed." : "",
      }));
    }
    return new Response(JSON.stringify(FOUND));
  });
  return sent;
}

test("each thread is shown under its board with its replies", async () => {
  backend();
  render(<BoardsPage onClose={() => {}} />);
  const board = await screen.findByRole("region", { name: "General Discussion" });
  expect(within(board).getByText("Test post")).toBeTruthy();
  expect(within(board).getByText("Blah blah blah!")).toBeTruthy();
  expect(within(board).getByText("Follow-up comments!")).toBeTruthy();
  expect(within(board).getByText("A secret.")).toBeTruthy();
});

test("a character's post is listed apart, since its thread is unknown", async () => {
  backend();
  render(<BoardsPage onClose={() => {}} />);
  const apart = await screen.findByRole("region", { name: "Posts with no known thread" });
  expect(within(apart).getByText("**Bold**")).toBeTruthy();
  expect(within(apart).getByText("Bethany Fennick")).toBeTruthy();
});

test("posts are new until marked read", async () => {
  backend();
  render(<BoardsPage onClose={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Mark 3 read" }));
  expect(screen.queryByText("new")).toBeNull();
});

test("a reply is sent to the thread it is under", async () => {
  const sent = backend();
  render(<BoardsPage onClose={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Reply" }));
  await userEvent.type(screen.getByLabelText("Post text"), "Agreed.");
  await userEvent.click(screen.getByRole("button", { name: "Send the reply" }));
  await waitFor(() => expect(sent).toEqual([
    { contents: "Agreed.", ooc: "", asPerson: "", parent: "t1" }]));
  expect(await screen.findByText("Posted.")).toBeTruthy();
});

test("a thread needs a title, and can be started as a character", async () => {
  const sent = backend();
  render(<BoardsPage onClose={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Start a thread" }));
  await userEvent.type(screen.getByLabelText("Post text"), "Hello.");
  const start = screen.getByRole("button", { name: "Start the thread" });
  expect((start as HTMLButtonElement).disabled).toBe(true);
  await userEvent.type(screen.getByLabelText("Thread title"), "Greetings");
  await userEvent.selectOptions(screen.getByLabelText("Post as"), "c1");
  // The page says what cannot be checked before anything is sent.
  expect(screen.getByText(/cannot be checked/)).toBeTruthy();
  await userEvent.click(start);
  await waitFor(() => expect(sent).toEqual([
    { contents: "Hello.", ooc: "", asPerson: "c1", board: "b1", title: "Greetings" }]));
  expect(await screen.findByText(/Posted as Bethany Fennick\. Where it landed/)).toBeTruthy();
});

test("the form offers out-of-character text only where the board shows it", async () => {
  const quiet: WorldBoards = { ...FOUND, boards: [{ ...FOUND.boards[0],
    show: { ooc: false, dice: false, instructions: false } }] };
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(quiet)));
  render(<BoardsPage onClose={() => {}} />);
  expect(await screen.findByText("Shows the post text alone")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Start a thread" }));
  expect(screen.getByLabelText("Post text")).toBeTruthy();
  expect(screen.queryByLabelText("Out of character")).toBeNull();
});

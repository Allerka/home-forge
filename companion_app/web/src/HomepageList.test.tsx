import { afterEach, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import HomepageList from "./HomepageList";
import { homepageNews, homepageWords } from "./homepageWords";

/**
 * The front page's list of recent articles: on or off, how many, which block,
 * and a rewrite on demand. Every choice is a plain drop-down.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BLOCKS = ["homepageContent1", "homepageContent2", "homepageContent3",
                "homepageContent4"];

function backend() {
  const sent: { url: string; method: string; body: unknown }[] = [];
  let held = { enabled: true, count: 10, block: BLOCKS[0] };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method === "GET") {
      return new Response(JSON.stringify({ ...held, blocks: BLOCKS, most: 50 }));
    }
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    sent.push({ url, method, body });
    if (method === "PUT") held = { ...held, ...body };
    return new Response(JSON.stringify({
      changed: true, articles: ["Norlish", "Android"], ...held, cleared: null,
    }));
  });
  return sent;
}

test("shows how the list is kept, as plain drop-downs", async () => {
  backend();
  render(<HomepageList />);
  const count = await screen.findByLabelText("how many articles");
  expect((count as HTMLSelectElement).value).toBe("10");
  expect(count.querySelectorAll("option")).toHaveLength(50);
  expect((screen.getByLabelText("which block") as HTMLSelectElement).value)
    .toBe("homepageContent1");
  expect(screen.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
});

test("saving sends what changed and says what the front page now lists", async () => {
  const sent = backend();
  render(<HomepageList />);
  await userEvent.selectOptions(await screen.findByLabelText("how many articles"), "5");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0].method).toBe("PUT");
  expect(sent[0].body).toEqual({ enabled: true, count: 5, block: "homepageContent1" });
  expect(await screen.findByText(/Updated the Recent Articles list on the front page \(Homepage block 1\): it shows the 2 most recent articles/)).toBeTruthy();
  expect(screen.getByText("Android")).toBeTruthy();
});

test("rewriting it now asks the backend to rewrite it", async () => {
  const sent = backend();
  render(<HomepageList />);
  await userEvent.click(await screen.findByRole("button", { name: "Rewrite it now" }));
  await waitFor(() => expect(sent).toEqual([
    { url: "/api/homepage/refresh", method: "POST", body: undefined }]));
});

test("a failure after a publish is said, and an unchanged list says so", () => {
  expect(homepageWords({ error: "the block holds text written by hand" }))
    .toMatch(/Could not update the Recent Articles list on the front page: the block holds text/);
  expect(homepageWords({ changed: false, articles: ["A", "B"] }))
    .toMatch(/already up to date/);
  expect(homepageWords({ off: true })).toMatch(/switched off/);
});

test("after a publish, the list is mentioned only when its articles change", () => {
  // Reordered, which nearly every publish does: nothing to say.
  expect(homepageNews({ changed: true, articles: ["B", "A"], added: [], dropped: [] }))
    .toBe("");
  expect(homepageNews({ changed: true, articles: ["C", "A"], added: ["C"], dropped: ["B"] }))
    .toBe("The Recent Articles list on the front page changed: C is now on it; B dropped off to make room.");
  expect(homepageNews({ error: "the block holds text written by hand" }))
    .toMatch(/Could not update/);
  expect(homepageNews({ off: true })).toBe("");
});

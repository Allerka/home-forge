import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import WorldTodoList from "./WorldTodoList";
import type { WorldTodo } from "./api";

/**
 * World Anvil's TODO list: shown with the site's own names for status and
 * priority, filtered into Open and Archived as the site's tabs are, and changed
 * from here with each change read back.
 */

const STATUSES = ["Incomplete", "In Progress", "In Review", "Complete", "Archived"]
  .map((label, value) => ({ value, label }));
const PRIORITIES = [[2, "Critical"], [1, "High"], [0, "Normal"], [-1, "Low"], [-2, "Trivial"]]
  .map(([value, label]) => ({ value: value as number, label: label as string }));

function item(over: Partial<WorldTodo> = {}): WorldTodo {
  return {
    id: "t1", title: "Dustfall Desert", description: "check the dunes",
    status: 2, statusName: "In Review", priority: 1, priorityName: "High",
    article: { id: "a1", title: "Dustfall Desert", slug: "dustfall-desert" }, ...over,
  };
}

function site(todos: WorldTodo[]) {
  const sent: { url: string; init?: RequestInit }[] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method === "PATCH" || init?.method === "POST") {
      sent.push({ url, init });
      const body = JSON.parse(String(init.body));
      const was = todos.find((t) => url.endsWith(t.id)) ?? item({ id: "new", article: null });
      const status = body.status ?? was.status;
      return Promise.resolve(new Response(JSON.stringify({ todo: {
        ...was, ...("title" in body ? { title: body.title } : {}),
        status, statusName: STATUSES[status as number].label,
      } })));
    }
    return Promise.resolve(new Response(JSON.stringify({
      todos, statuses: STATUSES, priorities: PRIORITIES,
      articles: [{ id: "a1", title: "Dustfall Desert" }, { id: "a2", title: "Norland" }],
    })));
  });
  vi.stubGlobal("fetch", fetcher);
  return sent;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("World Anvil's TODO list", () => {
  test("is shown under labelled columns, and opens the linked article", async () => {
    site([item()]);
    const onOpen = vi.fn();
    render(<WorldTodoList onOpen={onOpen} />);
    expect(await screen.findByText("check the dunes")).toBeDefined();
    for (const heading of ["Priority", "Status", "Item", "Description", "Article"]) {
      expect(screen.getByRole("columnheader", { name: heading })).toBeDefined();
    }
    expect((screen.getByLabelText("Priority of Dustfall Desert") as HTMLSelectElement).value).toBe("1");
    expect((screen.getByLabelText("Status of Dustfall Desert") as HTMLSelectElement).value).toBe("2");
    await userEvent.click(screen.getByRole("button", { name: "Dustfall Desert" }));
    expect(onOpen).toHaveBeenCalledWith("dustfall-desert");
  });

  test("is filtered into Open and Archived, as the site's tabs are", async () => {
    site([item(), item({ id: "t2", title: "Old one", description: "", status: 4,
                         statusName: "Archived" })]);
    render(<WorldTodoList onOpen={() => {}} />);
    await screen.findByText("check the dunes");
    expect(screen.queryByText("Old one")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Archived (1)" }));
    expect(screen.getByText("Old one")).toBeDefined();
    expect(screen.queryByText("check the dunes")).toBeNull();
  });

  test("a status picked is sent at once, and archiving moves it off Open", async () => {
    const sent = site([item()]);
    render(<WorldTodoList onOpen={() => {}} />);
    await screen.findByText("check the dunes");
    await userEvent.selectOptions(screen.getByLabelText("Status of Dustfall Desert"), "4");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].url).toBe("/api/todos/t1");
    expect(JSON.parse(String(sent[0].init?.body))).toEqual({ status: 4 });
    await waitFor(() => expect(screen.queryByText("check the dunes")).toBeNull());
    expect(screen.getByRole("button", { name: "Archived (1)" })).toBeDefined();
  });

  test("an item is added with every field, its article chosen from the full list", async () => {
    const sent = site([]);
    render(<WorldTodoList onOpen={() => {}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add an item" }));
    await userEvent.type(screen.getByLabelText("Title"), "Write the Bastion");
    await userEvent.type(screen.getByLabelText("Description"), "who built it");
    await userEvent.selectOptions(screen.getByLabelText("Priority of the item"), "2");
    const article = screen.getByLabelText("Article") as HTMLSelectElement;
    expect(within(article).getAllByRole("option").map((o) => o.textContent))
      .toEqual(["No article", "Dustfall Desert", "Norland"]);
    await userEvent.selectOptions(article, "a2");
    await userEvent.click(screen.getByRole("button", { name: "Add to World Anvil" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(JSON.parse(String(sent[0].init?.body))).toEqual({
      title: "Write the Bastion", description: "who built it", priority: 2, status: 0,
      article: "a2" });
  });

  test("is read again on request, so an item deleted on the site goes", async () => {
    let todos = [item(), item({ id: "t2", title: "Selftest TODO A", description: "" })];
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({
      todos, statuses: STATUSES, priorities: PRIORITIES, articles: [] })))));
    render(<WorldTodoList onOpen={() => {}} />);
    expect(await screen.findByText("Selftest TODO A")).toBeDefined();
    todos = [item()];
    await userEvent.click(screen.getByRole("button", { name: "Read from World Anvil" }));
    await waitFor(() => expect(screen.queryByText("Selftest TODO A")).toBeNull());
    expect(screen.getByText("check the dunes")).toBeDefined();
  });

  test("is left out when the site cannot be read", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("offline", { status: 409 }))));
    const { container } = render(<WorldTodoList onOpen={() => {}} />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container.textContent).toBe("");
  });
});

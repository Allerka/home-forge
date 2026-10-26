import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Sidebar from "./Sidebar";
import { joinMany, parseMany } from "./many";

/**
 * Sidebar fields that take several articles. The backend has sent a list for
 * them for a while; the editor gave each one a single select, so picking a
 * second article replaced the first, and several could only be had by typing
 * them in with a separator nobody was told about.
 */

const labels = [
  {
    label: "Included Organizations", key: "includedOrganizations", kind: "link",
    multi: true, options: ["Druids/Druidism", "Order of Dawn", "Star League"],
    closed: false, composed: false, offered: true, order: 3000,
  },
  {
    label: "Included Locations", key: "children", kind: "link", multi: true,
    options: ["Eastland"], closed: false, composed: false, offered: false, order: 3002,
    inverse: "each location's Location Under",
  },
  {
    label: "Owning Organization", key: "owner", kind: "link", multi: false,
    options: ["Order of Dawn", "Star League"], closed: false, composed: false,
    offered: true, order: 3001,
  },
];

function serving() {
  const saved: { label: string; value: string }[][] = [];
  const fetcher = vi.fn((url: string, init?: RequestInit) => {
    const answer = (body: unknown) =>
      Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
    if (url.includes("/sidebar") && init?.method === "PUT") {
      saved.push(JSON.parse(String(init.body)).rows);
      return answer({});
    }
    return answer({ template: "location", labels });
  });
  vi.stubGlobal("fetch", fetcher);
  return saved;
}

async function mounted(value: string) {
  const saved = serving();
  render(<Sidebar slug="earth" template="location"
    rows={[{ label: "Included Organizations", value }]} onSaved={() => {}} />);
  await waitFor(() =>
    expect(screen.getByRole("combobox", { name: "Add to Included Organizations" }))
      .toBeDefined());
  return saved;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("reading and writing several titles", () => {
  const options = labels[0].options;

  test("a single title is one", () => {
    expect(parseMany("Star League", options)).toEqual(["Star League"]);
  });

  test("the corpus's own shape splits on the slash", () => {
    expect(parseMany("Guyan/Sunspeech", ["Guyan", "Sunspeech"]))
      .toEqual(["Guyan", "Sunspeech"]);
  });

  test("a title holding a slash is not cut in two", () => {
    expect(parseMany("Druids/Druidism", options)).toEqual(["Druids/Druidism"]);
    expect(parseMany("Druids/Druidism; Star League", options))
      .toEqual(["Druids/Druidism", "Star League"]);
  });

  test("and is written with the separator that keeps it whole", () => {
    expect(joinMany(["Star League", "Order of Dawn"]))
      .toBe("Star League / Order of Dawn");
    expect(joinMany(["Druids/Druidism", "Star League"]))
      .toBe("Druids/Druidism; Star League");
    expect(parseMany(joinMany(["Druids/Druidism", "Star League"]), options))
      .toEqual(["Druids/Druidism", "Star League"]);
  });
});

describe("a field that takes several articles", () => {
  test("shows each one it holds", async () => {
    await mounted("Star League / Order of Dawn");
    expect(screen.getByRole("button", {
      name: "Remove Star League from Included Organizations" })).toBeDefined();
    expect(screen.getByRole("button", {
      name: "Remove Order of Dawn from Included Organizations" })).toBeDefined();
  });

  test("adding a second keeps the first", async () => {
    const saved = await mounted("Star League");
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Add to Included Organizations" }),
      "Order of Dawn");
    await userEvent.click(screen.getByRole("button", { name: "Save sidebar" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toEqual([
      { label: "Included Organizations", value: "Star League / Order of Dawn" }]);
  });

  test("the list offers only what is not chosen yet", async () => {
    await mounted("Star League");
    const add = screen.getByRole("combobox", { name: "Add to Included Organizations" });
    const offered = within(add).getAllByRole("option").map((o) => o.textContent);
    expect(offered).not.toContain("Star League");
    expect(offered).toContain("Order of Dawn");
  });

  test("one can be taken off without the others", async () => {
    const saved = await mounted("Star League / Order of Dawn");
    await userEvent.click(screen.getByRole("button", {
      name: "Remove Star League from Included Organizations" }));
    await userEvent.click(screen.getByRole("button", { name: "Save sidebar" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0][0].value).toBe("Order of Dawn");
  });

  test("a title not on the list can be typed in and added", async () => {
    const saved = await mounted("Star League");
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Add to Included Organizations" }),
      "Type something else…");
    await userEvent.type(
      screen.getByRole("textbox", { name: "Type an article for Included Organizations" }),
      "Written Since The Fetch{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Save sidebar" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0][0].value).toBe("Star League / Written Since The Fetch");
  });

  test("a field that takes one article keeps its single select", async () => {
    serving();
    render(<Sidebar slug="earth" template="location"
      rows={[{ label: "Owning Organization", value: "Star League" }]} onSaved={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Order of Dawn" })).toBeDefined());
    expect(screen.queryByRole("combobox", { name: /^Add to/ })).toBeNull();
  });

  test("a field World Anvil fills from the other side says where to set it", async () => {
    serving();
    render(<Sidebar slug="earth" template="location"
      rows={[{ label: "Included Locations", value: "Eastland" }]} onSaved={() => {}} />);
    await waitFor(() =>
      expect(screen.getByText(/World Anvil fills this from each location's Location Under/))
        .toBeDefined());
    expect(screen.queryByRole("combobox", { name: /^Add to/ })).toBeNull();
  });

  test("a re-render keeps the same drop-down, so an open list stays open", async () => {
    // Declared inside the sidebar, the pickers were new components on every
    // render, so React replaced the <select> and its open list shut. The page
    // re-renders on every health check, and the label list closed itself
    // while it was being scrolled.
    serving();
    const view = render(<Sidebar slug="earth" template="location"
      rows={[{ label: "Owning Organization", value: "Star League" }]} onSaved={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Order of Dawn" })).toBeDefined());
    const before = screen.getAllByRole("combobox");
    view.rerender(<Sidebar slug="earth" template="location"
      rows={[{ label: "Owning Organization", value: "Star League" }]} onSaved={() => {}} />);
    const after = screen.getAllByRole("combobox");
    expect(after).toHaveLength(before.length);
    after.forEach((box, i) => expect(box).toBe(before[i]));
  });
});

/**
 * World Anvil's editor prints a prompt under a sidebar field while it is being
 * edited: what the field is for, often with an example. The editor here shows
 * the same prompt, under the row the cursor is in, and nowhere else, since a
 * prompt under every row would bury the values.
 */
describe("a field's prompt", () => {
  const PROMPT = "How many people live here, roughly.";
  const hinted = [
    {
      label: "Population", key: "population", kind: "text", multi: false,
      options: [], closed: false, composed: false, offered: true, order: 3000,
      hint: PROMPT,
    },
    {
      label: "Owning Organization", key: "owner", kind: "link", multi: false,
      options: ["Order of Dawn"], closed: false, composed: false,
      offered: true, order: 3001, hint: "",
    },
  ];

  async function shown() {
    vi.stubGlobal("fetch", vi.fn(() =>
      Promise.resolve(new Response(
        JSON.stringify({ template: "location", labels: hinted }), { status: 200 }))));
    render(<Sidebar slug="earth" template="location" rows={[
      { label: "Population", value: "8 million" },
      { label: "Owning Organization", value: "Order of Dawn" },
    ]} onSaved={() => {}} />);
    await waitFor(() => expect(screen.getByDisplayValue("8 million")).toBeDefined());
    return userEvent.setup();
  }

  test("shows under the row being edited, and only then", async () => {
    const user = await shown();
    expect(screen.queryByText(PROMPT)).toBeNull();
    await user.click(screen.getByDisplayValue("8 million"));
    expect(screen.getByText(PROMPT)).toBeDefined();
  });

  test("goes when the cursor moves to another row", async () => {
    const user = await shown();
    await user.click(screen.getByDisplayValue("8 million"));
    await user.click(screen.getAllByDisplayValue("Order of Dawn")[0]);
    expect(screen.queryByText(PROMPT)).toBeNull();
  });

  test("stays while the cursor moves within the row", async () => {
    const user = await shown();
    await user.click(screen.getByDisplayValue("8 million"));
    await user.click(screen.getAllByDisplayValue("Population")[0]);
    expect(screen.getByText(PROMPT)).toBeDefined();
  });
});

describe("labels this kind of article sets aside", () => {
  const offeredOn = (select: HTMLElement) =>
    [...select.querySelectorAll("option")].map((o) => o.textContent);

  test("are not offered for a row", async () => {
    serving();
    render(<Sidebar slug="earth" template="location" aside={["Included Organizations"]}
      rows={[{ label: "Owning Organization", value: "" }]} onSaved={() => {}} />);
    await waitFor(() => expect(screen.getByDisplayValue("Owning Organization")).toBeDefined());
    const names = offeredOn(screen.getByDisplayValue("Owning Organization"));
    expect(names).toContain("Owning Organization");
    expect(names).not.toContain("Included Organizations");
  });

  test("but a row that already holds one keeps it", async () => {
    await mountedAside();
    const names = offeredOn(screen.getAllByRole("combobox")[0]);
    expect(names).toContain("Included Organizations");
  });

  async function mountedAside() {
    serving();
    render(<Sidebar slug="earth" template="location" aside={["Included Organizations"]}
      rows={[{ label: "Included Organizations", value: "Star League" }]}
      onSaved={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Add to Included Organizations" }))
        .toBeDefined());
  }
});

describe("removing a row", () => {
  async function shown(rows: { label: string; value: string }[]) {
    const saved = serving();
    render(<Sidebar slug="earth" template="location" rows={rows} onSaved={() => {}} />);
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Add to Included Organizations" }))
        .toBeDefined());
    return saved;
  }

  test("a field a push sends is emptied, so the push clears it on the site", async () => {
    const saved = await shown([
      { label: "Included Organizations", value: "Star League" },
      { label: "Symbol", value: "A ring" },
    ]);
    await userEvent.click(screen.getAllByTitle(/next push clears it/)[0]);
    expect(screen.getByText(/the next push clears Included Organizations/)).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Save sidebar" }));
    expect(saved[0]).toEqual([
      { label: "Included Organizations", value: "" },
      { label: "Symbol", value: "A ring" },
    ]);
  });

  test("an emptied row stays to be cleared, and a row with no field goes outright", async () => {
    const saved = await shown([
      { label: "Included Organizations", value: "" },
      { label: "Symbol", value: "A ring" },
    ]);
    // The emptied row offers nothing to press; only Symbol can be removed.
    expect(screen.getAllByTitle(/^Remove this row/)).toHaveLength(1);
    await userEvent.click(screen.getByTitle(/^Remove this row/));
    await userEvent.click(screen.getByRole("button", { name: "Save sidebar" }));
    expect(saved[0]).toEqual([{ label: "Included Organizations", value: "" }]);
  });
});

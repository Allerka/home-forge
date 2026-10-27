import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ArticleImages from "./ArticleImages";
import type { ArticleImage, ImageSlot } from "./api";

/**
 * The pictures an article holds.
 *
 * Uploading is not offered because World Anvil cannot do it: its own
 * documentation says the image endpoint will not take a binary. Attaching one
 * already on the site is what this does.
 *
 * Titles repeat. Three pairs in this library share one and twenty-odd are
 * called "untitled", so the picker carries the id — it is the only thing that
 * tells two of them apart.
 */

const SLOTS: ImageSlot[] = [
  { key: "portrait", label: "Portrait Image", id: 4249236 },
  { key: "cover", label: "Cover", id: null },
];

function held(): ArticleImage[] {
  return [{
    key: "portrait", label: "Portrait Image", id: 4249236,
    title: "aldwin vi.png", url: "u", width: 1, height: 1,
  }];
}

function serving(over: Record<string, unknown> = {}) {
  const sent: { url: string; method: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") {
      sent.push({ url, method, body: JSON.parse(String(init?.body)) });
      return Promise.resolve(new Response(JSON.stringify({
        slug: "aldwin-vi", key: "portrait", id: 7, verified: true,
        images: held(), ...over,
      }), { status: 200 }));
    }
    return Promise.resolve(new Response(JSON.stringify({
      read: "x", failed: [], fetched: {}, folders: [],
      counts: { images: 2, unused: 0, empty: 0, articlesWithout: 0, bytes: 0 },
      images: [
        { id: "7", folder: "-1", title: "jennifer i.png", url: "u", pageUrl: "p",
          state: "public", size: 10, empty: false, usedBy: [] },
        { id: "8", folder: "-1", title: "jennifer i.png", url: "u", pageUrl: "p",
          state: "public", size: 10, empty: false, usedBy: [] },
      ],
      articlesWithout: [],
    }), { status: 200 }));
  });
  return sent;
}

function mounted(slots = SLOTS, over: Record<string, unknown> = {}) {
  const sent = serving(over);
  const onChanged = vi.fn();
  render(
    <ArticleImages slug="aldwin-vi" images={held()} slots={slots}
      onChanged={onChanged} />,
  );
  return { sent, onChanged };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what it shows", () => {
  test("a slot per image field, with what is in it", () => {
    mounted();
    expect(screen.getByText("Portrait Image")).toBeDefined();
    expect(screen.getByText("aldwin vi.png")).toBeDefined();
    expect(screen.getByText("Cover")).toBeDefined();
    expect(screen.getByText("none")).toBeDefined();
  });

  test("says uploading cannot be done here", () => {
    mounted();
    expect(screen.getByText(/uploading is not possible through the API/)).toBeDefined();
  });

  test("a template with no image field says what to do instead", () => {
    mounted([]);
    expect(screen.getByText(/has to be an/)).toBeDefined();
    expect(screen.getByText("[img:id|nolink]")).toBeDefined();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});

describe("attaching one", () => {
  test("the picker carries the id, since titles repeat", async () => {
    mounted();
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(screen.getAllByRole("combobox").length).toBe(2));
    // Both of these are called "jennifer i.png" on the site. Without the id
    // the two rows are indistinguishable.
    const offered = Array.from(
      screen.getByLabelText("Portrait Image").querySelectorAll("option"),
    ).map((o) => o.textContent);
    expect(offered).toContain("jennifer i.png · 7");
    expect(offered).toContain("jennifer i.png · 8");
  });

  test("choosing one sends the field and the id", async () => {
    const { sent } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(screen.getAllByRole("combobox").length).toBe(2));
    await userEvent.selectOptions(screen.getByLabelText("Portrait Image"), "8");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].method).toBe("PUT");
    expect(sent[0].body).toEqual({ key: "portrait", id: 8 });
  });

  test("clearing one sends null rather than nothing", async () => {
    const { sent } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(screen.getAllByRole("combobox").length).toBe(2));
    await userEvent.selectOptions(screen.getByLabelText("Portrait Image"), "");
    await waitFor(() => expect(sent.length).toBe(1));
    expect(sent[0].body).toEqual({ key: "portrait", id: null });
  });

  test("hands back what the article carries afterwards", async () => {
    const { onChanged } = mounted();
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(screen.getAllByRole("combobox").length).toBe(2));
    await userEvent.selectOptions(screen.getByLabelText("Cover"), "7");
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  test("a change the site did not keep is reported", async () => {
    mounted(SLOTS, { verified: false });
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(screen.getAllByRole("combobox").length).toBe(2));
    await userEvent.selectOptions(screen.getByLabelText("Cover"), "7");
    await waitFor(() =>
      expect(screen.getByText(/took the change but did not keep it/)).toBeDefined());
  });

  test("the library is only read once the picker is opened", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
      return Promise.resolve(new Response(JSON.stringify({
        read: "x", failed: [], fetched: {}, folders: [],
        counts: { images: 0, unused: 0, empty: 0, articlesWithout: 0, bytes: 0 },
        images: [], articlesWithout: [],
      }), { status: 200 }));
    });
    render(<ArticleImages slug="aldwin-vi" images={held()} slots={SLOTS}
      onChanged={() => {}} />);
    expect(asked).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "change" }));
    await waitFor(() => expect(asked).toContain("/api/images"));
  });
});

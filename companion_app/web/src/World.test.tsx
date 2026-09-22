import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import World from "./World";
import type { WorldStatus } from "./api";

/**
 * The world's own prose, which lives in three files rather than on the site
 * alone. This page does not edit it — it says what each side holds and moves
 * it one way or the other.
 *
 * Pulling overwrites the files, so it asks first when they differ. A field the
 * converter cannot send back unchanged is held rather than mangled.
 */
function world(over: Partial<WorldStatus> = {}): WorldStatus {
  return {
    title: "Meridia",
    url: "https://example.invalid/w/meridia",
    groups: [
      {
        group: "foundation", file: "meridia/_world/Meridia_world_foundation.md",
        title: "Meridia — World Foundation", present: true,
        fields: [
          { label: "Goal", key: "foundationGoal", words: 36 },
          { label: "Tone", key: "foundationThemeTone", words: 166 },
        ],
      },
    ],
    changed: [],
    refused: [],
    unknown: {},
    ...over,
  };
}

function serving(body: WorldStatus, after?: WorldStatus) {
  const sent: string[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") sent.push(`${method} ${url}`);
    return Promise.resolve(new Response(
      JSON.stringify(method === "GET" ? body : (after ?? body)), { status: 200 }));
  });
  return sent;
}

async function ready(body = world(), after?: WorldStatus) {
  const sent = serving(body, after);
  render(<World onClose={() => {}} />);
  await waitFor(() => expect(screen.getByText(/the prose behind/)).toBeDefined());
  return { sent };
}

beforeEach(() => vi.stubGlobal("confirm", () => true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("what it shows", () => {
  test("each group, its file, and what each field weighs", async () => {
    await ready();
    expect(screen.getByText("Meridia — World Foundation")).toBeDefined();
    expect(screen.getByText(/Meridia_world_foundation.md/)).toBeDefined();
    expect(screen.getByText("166 words")).toBeDefined();
  });

  test("a field both sides agree on says so", async () => {
    await ready();
    expect(screen.getAllByText("matches").length).toBe(2);
  });

  test("a file not written yet is marked", async () => {
    const w = world();
    w.groups[0].present = false;
    await ready(w);
    expect(screen.getByText(/not written yet/)).toBeDefined();
  });

  test("a field the file changed is named with its length", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }));
    expect(screen.getByText("the file has 40 words")).toBeDefined();
  });

  test("a field the file empties is called that, not a change of length", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 0, remote: 36, emptying: true }],
    }));
    expect(screen.getByText("the file empties it")).toBeDefined();
  });

  test("a field that cannot be sent back is held, and says why", async () => {
    await ready(world({
      refused: [{ key: "settingRules", label: "Rules",
                  refused: "an ordered list, which this tool's converter does not keep." }],
    }));
    expect(screen.getByText(/Held back: Rules/)).toBeDefined();
    expect(screen.getByText(/ordered list/)).toBeDefined();
  });

  test("a heading naming no field is reported rather than lost quietly", async () => {
    await ready(world({ unknown: { foundation: ["Notes To Self"] } }));
    expect(screen.getByText(/Notes To Self/)).toBeDefined();
    expect(screen.getByText(/naming no field/)).toBeDefined();
  });
});

describe("moving it", () => {
  test("nothing to send means nothing to press", async () => {
    await ready();
    expect(screen.getByRole("button", { name: /Push 0 changes/ }))
      .toHaveProperty("disabled", true);
  });

  test("pushing sends what the files say", async () => {
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ pushed: ["foundationGoal"], failed: [], verified: true }));
    await userEvent.click(screen.getByRole("button", { name: /Push 1 change/ }));
    await waitFor(() => expect(sent).toContain("POST /api/world/push"));
    await waitFor(() => expect(screen.getByText("Sent 1 field.")).toBeDefined());
  });

  test("a push the site did not keep names the field", async () => {
    await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ pushed: [], failed: ["foundationGoal"], verified: false }));
    await userEvent.click(screen.getByRole("button", { name: /Push 1 change/ }));
    await waitFor(() =>
      expect(screen.getByText(/did not keep foundationGoal/)).toBeDefined());
  });

  test("pulling over local changes asks first", async () => {
    const asked = vi.fn((_m?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }), world({ written: ["foundation"] }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    expect(String(asked.mock.calls[0][0])).toMatch(/local changes would go/);
    await waitFor(() => expect(sent).toContain("POST /api/world/pull"));
  });

  test("and answering no pulls nothing", async () => {
    vi.stubGlobal("confirm", () => false);
    const { sent } = await ready(world({
      changed: [{ group: "foundation", key: "foundationGoal", label: "Goal",
                  local: 40, remote: 36, emptying: false }],
    }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    expect(sent).toEqual([]);
  });

  test("pulling with nothing local to lose does not ask", async () => {
    const asked = vi.fn((_m?: string) => true);
    vi.stubGlobal("confirm", asked);
    const { sent } = await ready(world(), world({ written: [] }));
    await userEvent.click(screen.getByRole("button", { name: "Pull from World Anvil" }));
    await waitFor(() => expect(sent).toContain("POST /api/world/pull"));
    expect(asked).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(screen.getByText(/already said what the site says/)).toBeDefined());
  });
});

import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Timelines from "./Timelines";
import type { PendingHistories } from "./api";

/**
 * The timeline entries a publish check found to send. Everything is ticked; an
 * entry taken out is left as it is on the site.
 */

const found: PendingHistories = {
  entries: [
    { book: "ce", key: "180-Secundo-14", heading: "14 Secundo, CE 180",
      title: "Siege of Lowbridge", kind: "update", fields: ["content", "location"] },
    { book: "ad", key: "4279", heading: "4279 AD",
      title: "Births of Ravello Petros and Martia Whitby", kind: "new", fields: [] },
  ],
  untitled: 2,
  unreadable: [],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("timeline entries in a check", () => {
  test("each says its timeline and what moved", () => {
    render(<Timelines found={found} skipped={new Set()} busy={false}
      onToggle={() => {}} onSend={() => {}} />);
    expect(screen.getByText("2 timeline entries to send")).toBeDefined();
    expect(screen.getByText("· text, location")).toBeDefined();
    expect(screen.getByText("· new, created public")).toBeDefined();
    expect(screen.getByText("AD")).toBeDefined();
    expect(screen.getByText(/2 new entries have no title yet/)).toBeDefined();
  });

  test("the button sends only the ticked ones", async () => {
    const onSend = vi.fn();
    render(<Timelines found={found} skipped={new Set(["ce:180-Secundo-14"])} busy={false}
      onToggle={() => {}} onSend={onSend} />);
    await userEvent.click(screen.getByRole("button", { name: "Send 1 timeline entry" }));
    expect(onSend).toHaveBeenCalledWith([found.entries[1]]);
  });

  test("unticking one asks to take it out", async () => {
    const onToggle = vi.fn();
    render(<Timelines found={found} skipped={new Set()} busy={false}
      onToggle={onToggle} onSend={() => {}} />);
    await userEvent.click(screen.getByLabelText("Send Siege of Lowbridge"));
    expect(onToggle).toHaveBeenCalledWith("ce:180-Secundo-14");
  });

  test("nothing to send says so", () => {
    render(<Timelines found={{ entries: [], untitled: 0, unreadable: [] }}
      skipped={new Set()} busy={false} onToggle={() => {}} onSend={() => {}} />);
    expect(screen.getByText("Timelines: nothing to send")).toBeDefined();
  });

  test("a failure to check them is said", () => {
    render(<Timelines found={{ entries: [], untitled: 0, unreadable: [], error: "no answer" }}
      skipped={new Set()} busy={false} onToggle={() => {}} onSend={() => {}} />);
    expect(screen.getByText(/could not be checked: no answer/)).toBeDefined();
  });
});

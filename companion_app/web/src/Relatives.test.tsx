import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Relatives from "./Relatives";
import type { Relative } from "./api";

/**
 * The parents the site holds for an article.
 *
 * Read-only, and the panel has to say so. They are set in World Anvil's
 * character relationships panel rather than in the article's fields, so there
 * is nothing in the canon file for them to be edited in, and somebody who
 * changed one here would be changing nothing.
 */

function parent(over: Partial<Relative> = {}): Relative {
  return {
    key: "parentBiological1",
    label: "Parent",
    title: "Lucilia Norland",
    wa_id: "a227def3",
    slug: "lucilia-norland",
    ...over,
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("what it shows", () => {
  test("both parents, named", () => {
    render(
      <Relatives
        relatives={[
          parent(),
          parent({ key: "parentBiological2", title: "Aldwin I", slug: "aldwin-i" }),
        ]}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByText("Parents")).toBeDefined();
    expect(screen.getByRole("button", { name: "Lucilia Norland" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Aldwin I" })).toBeDefined();
  });

  test("one parent is not called parents", () => {
    render(<Relatives relatives={[parent()]} onOpen={() => {}} />);
    expect(screen.getByText("Parent")).toBeDefined();
    expect(screen.queryByText("Parents")).toBeNull();
  });

  test("says where they come from and that they cannot be edited", () => {
    render(<Relatives relatives={[parent()]} onOpen={() => {}} />);
    expect(screen.getByText(/relationships panel/)).toBeDefined();
    expect(screen.getByText(/not editable here/)).toBeDefined();
  });

  test("an adoptive parent is marked as one", () => {
    render(
      <Relatives
        relatives={[parent({ key: "parentAdopting1", label: "Adoptive parent" })]}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByText(/adoptive parent/)).toBeDefined();
  });

  test("a biological parent carries no qualifier", () => {
    render(<Relatives relatives={[parent()]} onOpen={() => {}} />);
    expect(screen.queryByText(/· parent/)).toBeNull();
  });

  test("an article with none draws nothing at all", () => {
    const { container } = render(<Relatives relatives={[]} onOpen={() => {}} />);
    expect(container.firstChild).toBeNull();
  });
});

describe("opening one", () => {
  test("a parent that is an entity here opens it", async () => {
    const onOpen = vi.fn();
    render(<Relatives relatives={[parent()]} onOpen={onOpen} />);
    await userEvent.click(screen.getByRole("button", { name: "Lucilia Norland" }));
    expect(onOpen).toHaveBeenCalledWith("lucilia-norland");
  });

  test("a parent with no entity here is named, not offered", () => {
    render(
      <Relatives
        relatives={[parent({ title: "Someone Else", slug: null })]}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByText("Someone Else")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Someone Else" })).toBeNull();
  });

  test("and says why it is not a link", () => {
    render(
      <Relatives
        relatives={[parent({ title: "Someone Else", slug: null })]}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByTitle(/No entity here carries that article/)).toBeDefined();
  });
});

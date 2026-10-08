import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import MapCanvas from "./MapCanvas";
import type { WorldMap } from "./api";

/**
 * Where a click on the map puts a pin. World Anvil counts x in image pixels
 * from the left and y up from the bottom, so a click near the top of the image
 * is a large y.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const MAP: WorldMap = {
  id: "m1", title: "World Map", pins: 1, image: "https://example.invalid/map.png",
  places: [{ id: "k1", title: "Norland City", x: 3684, y: 3808, picture: "" }],
};

function shown() {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ types: [] })));
  render(<MapCanvas map={MAP} articles={[]} onAdded={() => {}} />);
  const image = screen.getByAltText("World Map") as HTMLImageElement;
  // jsdom lays nothing out, so the image's size on screen and in pixels are set.
  Object.defineProperty(image, "naturalWidth", { value: 5200 });
  Object.defineProperty(image, "naturalHeight", { value: 4800 });
  image.getBoundingClientRect = () => ({ left: 100, top: 50, width: 520, height: 480,
    right: 620, bottom: 530, x: 100, y: 50, toJSON: () => ({}) });
  fireEvent.load(image);
  return image;
}

test("a pin already there is drawn where its coordinates put it", () => {
  shown();
  const pin = screen.getByTitle("Norland City");
  expect(pin.style.left).toBe(`${(3684 / 5200) * 100}%`);
  expect(pin.style.top).toBe(`${(1 - 3808 / 4800) * 100}%`);
});

test("a click becomes image pixels from the left and up from the bottom", () => {
  const image = shown();
  // A tenth of the way across and a quarter of the way down the image.
  fireEvent.click(image, { clientX: 100 + 52, clientY: 50 + 120 });
  expect(screen.getByText(/Placed at 520 across, 3600 up/)).toBeTruthy();
});

import { expect, test } from "vitest";
import { OTHER, pinKind } from "./pinKinds";

test("a type's name is what it shows and its colour", () => {
  expect(pinKind("City, Red")).toEqual({ kind: "City", colour: "Red" });
  expect(pinKind("Alchemist, Flat Black")).toEqual({ kind: "Alchemist", colour: "Flat Black" });
});

test("a comma inside either half does not split it wrong", () => {
  expect(pinKind("Ancient Column, Flat, Black"))
    .toEqual({ kind: "Ancient Column", colour: "Flat Black" });
  expect(pinKind("Mine, Cart, Flat Black")).toEqual({ kind: "Mine, Cart", colour: "Flat Black" });
});

test("a name with no colour is filed under Other", () => {
  expect(pinKind("Town")).toEqual({ kind: "Town", colour: OTHER });
  expect(pinKind("Large Village or Small Town")).toEqual(
    { kind: "Large Village or Small Town", colour: OTHER });
});

/**
 * A pin type's name split into what it shows and its colour, for filtering
 * World Anvil's 616 pin types.
 *
 * Nearly every name is "kind, colour": "City, Red", "Alchemist, Flat Black".
 * A few put a comma inside one half or the other: "Ancient Column, Flat, Black"
 * and "Mine, Cart, Flat Black". Three have no colour at all ("Town"), and are
 * filed under Other.
 */

const COLOURS = ["Flat Black", "Flat White", "Black", "Blue", "Green", "Grey",
                 "Orange", "Red", "Violet", "Yellow"];

export const OTHER = "Other";

export function pinKind(title: string): { kind: string; colour: string } {
  const parts = title.split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length >= 3 && parts[parts.length - 2] === "Flat"
      && COLOURS.includes(`Flat ${parts[parts.length - 1]}`)) {
    return { kind: parts.slice(0, -2).join(", "),
             colour: `Flat ${parts[parts.length - 1]}` };
  }
  if (parts.length >= 2 && COLOURS.includes(parts[parts.length - 1])) {
    return { kind: parts.slice(0, -1).join(", "), colour: parts[parts.length - 1] };
  }
  return { kind: title.trim(), colour: OTHER };
}

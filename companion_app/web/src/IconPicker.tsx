import { useEffect, useMemo, useRef, useState } from "react";
import type { IconChoice, IconStatus } from "./api";
import { listIcons, pushIcon } from "./api";

/**
 * The article's icon: a Font Awesome or RPG Awesome class name that World Anvil
 * stores as a plain string, so it is held in frontmatter and pushed like the
 * category.
 *
 * 2,488 of them, so the grid only renders what the search matches. The glyphs
 * come from the vendored sets; World Anvil uses Font Awesome Pro, and a Pro-only
 * icon shows here as a blank square while rendering properly on the site.
 */
export default function IconPicker({
  slug,
  value,
  live,
  onPushed,
  onChange,
}: {
  slug: string;
  value: string;
  /** What the article carries, read once when the article was opened. */
  live: IconStatus | null;
  /** Called after sending the icon, so the one reading is taken again. */
  onPushed: (next: IconStatus) => void;
  onChange: (next: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [icons, setIcons] = useState<IconChoice[]>([]);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open && icons.length === 0) void listIcons().then(setIcons);
  }, [open, icons.length]);

  useEffect(() => {
    if (!open) return;
    function away(e: MouseEvent) {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  // World Anvil stores what its picker wrote, and some of those carry no style
  // — `fa-building-columns` rather than `fa-solid fa-building-columns`. Pro
  // renders that; the free set needs the style, so one is assumed for the
  // preview only. What gets pushed is whatever the file says.
  const preview = useMemo(() => {
    const cls = value.trim();
    if (!cls || cls.startsWith("ra ")) return cls;
    return /fa-(solid|regular|light|thin|brands|duotone|sharp)/.test(cls)
      ? cls
      : `fa-solid ${cls}`;
  }, [value]);

  // Font Awesome gives many icons several names — bank, building-columns,
  // institution, museum and university are one picture — and all of them are
  // offered, because a name that is not there cannot be searched for and the
  // article's own icon looked missing. Saying which are the same keeps the
  // repeats from reading as a fault.
  const alsoKnownAs = useMemo(() => {
    const by = new Map<string, string[]>();
    for (const icon of icons) {
      if (!icon.glyph) continue;
      by.set(icon.glyph, [...(by.get(icon.glyph) ?? []), icon.name]);
    }
    for (const [glyph, names] of by) if (names.length < 2) by.delete(glyph);
    return by;
  }, [icons]);

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return icons.slice(0, 96);
    return icons.filter((i) => i.name.includes(needle)).slice(0, 180);
  }, [icons, query]);

  async function send() {
    setBusy(true);
    try {
      onPushed(await pushIcon(slug));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative" ref={box}>
      <span className="mb-0.5 flex items-baseline gap-1 text-slate-500">
        wa_icon
        {live?.tracked && live.differs && (
          <>
            <span className="text-amber-700">
              · World Anvil has {live.live || "none"}
            </span>
            <button
              onClick={send}
              disabled={busy}
              className="rounded bg-slate-800 px-1.5 py-px text-[11px] font-medium text-white disabled:opacity-50"
            >
              {busy ? "Sending…" : "Send it"}
            </button>
          </>
        )}
        {live?.tracked && !live.differs && value && (
          <span className="text-slate-400">· on the article</span>
        )}
      </span>

      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 rounded border border-slate-300 bg-white px-1.5 py-1 text-left"
      >
        {value ? (
          <i className={`${preview} w-5 text-center text-base text-slate-700`} aria-hidden />
        ) : (
          <span className="w-5 text-center text-slate-300">·</span>
        )}
        <span className="flex-1 truncate font-mono text-[11px] text-slate-600">
          {value || "none"}
        </span>
      </button>

      {open && (
        <div className="absolute z-20 mt-1 w-[26rem] rounded border border-slate-300 bg-white p-2 shadow-lg">
          <div className="mb-2 flex gap-2">
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search ${icons.length || "…"} icons`}
              className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs outline-none focus:border-slate-500"
            />
            <button
              onClick={() => {
                onChange("");
                setOpen(false);
              }}
              className="rounded border border-slate-300 px-2 text-xs text-slate-600 hover:bg-slate-100"
            >
              Clear
            </button>
          </div>
          {/* Big enough to tell a castle from a keep without leaning in. */}
          <div className="grid max-h-80 grid-cols-6 gap-1 overflow-y-auto">
            {shown.map((icon) => (
              <button
                key={icon.cls}
                title={
                  `${icon.cls}  ·  ${icon.set}` +
                  (alsoKnownAs.get(icon.glyph ?? "")?.length
                    ? `
also: ${alsoKnownAs
                        .get(icon.glyph ?? "")!
                        .filter((n) => n !== icon.name)
                        .join(", ")}`
                    : "")
                }
                onClick={() => {
                  onChange(icon.cls);
                  setOpen(false);
                }}
                className={`flex h-14 flex-col items-center justify-center gap-0.5 rounded hover:bg-slate-100 ${
                  icon.cls === value ? "bg-slate-800 text-white hover:bg-slate-800" : ""
                }`}
              >
                <i className={`${icon.cls} text-2xl leading-none`} aria-hidden />
                <span className="w-full truncate px-0.5 text-[9px] leading-none opacity-60">
                  {icon.name}
                </span>
              </button>
            ))}
            {shown.length === 0 && (
              <p className="col-span-6 p-2 text-xs text-slate-500">
                Nothing matches that.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

import { useEffect, useMemo, useRef, useState } from "react";
import type { RefObject, TextareaHTMLAttributes } from "react";
import type { LinkTarget } from "./api";
import { linkTargets } from "./api";

/**
 * A text box that links an article as it is typed.
 *
 * Typing `@[` opens a list of every article, and what is typed after it
 * narrows the list. Enter, Tab or a click puts the link in, written as World
 * Anvil's mention, `@[Title](kind:id)`; Escape closes the list and leaves the
 * text as typed. Other names are in the list too, so "Southmere City" finds
 * Harborough and the link keeps the name typed.
 */

// The `@[` being typed, up to the caret: no closing bracket and no new line yet.
const OPEN = /@\[([^\]\n@]{0,80})$/;

let loading: Promise<LinkTarget[]> | null = null;

/** The targets, read once and shared by every box on the page. */
function targetsOnce(): Promise<LinkTarget[]> {
  if (!loading) {
    loading = linkTargets().then((r) => r.targets).catch((e) => {
      loading = null;
      throw e;
    });
  }
  return loading;
}

/** Forget the list, so the next box to open reads it again. For tests. */
export function forgetTargets() {
  loading = null;
}

const name = (t: LinkTarget) => t.alias || t.title;

/** What the link shows: the name, less a title's own "The", which the prose
 *  keeps outside the link in its own case ("the @[Border War](…)"). */
const shown = (t: LinkTarget) => name(t).replace(/^the\s+/i, "");

/** The targets a query matches: those it starts first, then those holding it. */
export function matching(targets: LinkTarget[], query: string): LinkTarget[] {
  const q = query.trim().toLowerCase();
  if (!q) return targets;
  const starts: LinkTarget[] = [];
  const holds: LinkTarget[] = [];
  for (const t of targets) {
    const n = name(t).toLowerCase();
    if (n.startsWith(q) || shown(t).toLowerCase().startsWith(q)) starts.push(t);
    else if (n.includes(q)) holds.push(t);
  }
  return [...starts, ...holds];
}

/** The mention for a target, with the text after the caret it replaces. */
export function linked(value: string, start: number, caret: number, t: LinkTarget) {
  const tag = `@[${shown(t)}](${t.target})`;
  // A closing bracket typed by hand would be left over after the tag.
  const rest = value.slice(caret).startsWith("]") ? value.slice(caret + 1) : value.slice(caret);
  return { value: value.slice(0, start) + tag + rest, caret: start + tag.length };
}

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & {
  value: string;
  onChange: (next: string) => void;
  /** The box's own ref, for a caller that measures it (`useBoxSize`). */
  ref?: RefObject<HTMLTextAreaElement | null>;
};

export default function LinkTyping({
  value, onChange, onKeyDown, onBlur, ref, ...rest
}: Props) {
  const box = useRef<HTMLTextAreaElement | null>(null);
  const both = (el: HTMLTextAreaElement | null) => {
    box.current = el;
    if (ref) ref.current = el;
  };
  const [targets, setTargets] = useState<LinkTarget[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<{ start: number; caret: number; query: string } | null>(null);
  const [at, setAt] = useState(0);
  const [upward, setUpward] = useState(false);
  // An `@[` closed with Escape stays closed until another is typed.
  const [dismissed, setDismissed] = useState<number | null>(null);
  const caretAfter = useRef<number | null>(null);

  const shown = useMemo(
    () => (open && targets ? matching(targets, open.query) : []),
    [open, targets],
  );

  useEffect(() => {
    if (caretAfter.current === null || !box.current) return;
    box.current.setSelectionRange(caretAfter.current, caretAfter.current);
    caretAfter.current = null;
  }, [value]);

  function look(text: string, caret: number) {
    const found = OPEN.exec(text.slice(0, caret));
    if (!found) {
      setOpen(null);
      setDismissed(null);
      return;
    }
    const start = caret - found[0].length;
    if (start === dismissed) return;
    if (!open && box.current) {
      // Below the box where there is room for the list, above it where not:
      // the last field on the page would have it cut off by the window.
      const rect = box.current.getBoundingClientRect();
      setUpward(window.innerHeight - rect.bottom < 300 && rect.top > window.innerHeight - rect.bottom);
    }
    setOpen((was) => {
      if (!was || was.query !== found[1]) setAt(0);
      return { start, caret, query: found[1] };
    });
    if (!targets) {
      targetsOnce().then(setTargets).catch((e) => setError(String(e)));
    }
  }

  function choose(t: LinkTarget) {
    if (!open) return;
    const next = linked(value, open.start, open.caret, t);
    caretAfter.current = next.caret;
    setOpen(null);
    onChange(next.value);
  }

  return (
    <div className="relative">
      <textarea
        ref={both}
        {...rest}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          look(e.target.value, e.target.selectionStart);
        }}
        onSelect={(e) => {
          const el = e.currentTarget;
          if (open) look(el.value, el.selectionStart);
        }}
        onBlur={(e) => {
          setOpen(null);
          onBlur?.(e);
        }}
        onKeyDown={(e) => {
          if (open && shown.length > 0) {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const step = e.key === "ArrowDown" ? 1 : -1;
              setAt((i) => (i + step + shown.length) % shown.length);
              return;
            }
            if (e.key === "Enter" || e.key === "Tab") {
              e.preventDefault();
              choose(shown[Math.min(at, shown.length - 1)]);
              return;
            }
          }
          if (open && e.key === "Escape") {
            e.preventDefault();
            setDismissed(open.start);
            setOpen(null);
            return;
          }
          onKeyDown?.(e);
        }}
      />
      {open && (
        <div
          role="listbox"
          aria-label="link to"
          className={`absolute left-0 z-20 ${upward ? "bottom-full mb-1" : "mt-1"} max-h-72 w-[28rem] max-w-full overflow-y-auto rounded border border-slate-300 bg-white text-xs shadow-lg`}
        >
          {error ? (
            <p className="px-2 py-1.5 text-red-700">{error}</p>
          ) : !targets ? (
            <p className="px-2 py-1.5 text-slate-500">Reading the articles…</p>
          ) : shown.length === 0 ? (
            <p className="px-2 py-1.5 text-slate-500">No article is called that.</p>
          ) : (
            shown.map((t, i) => (
              <div
                key={`${t.target}|${name(t)}`}
                role="option"
                aria-selected={i === at}
                ref={i === at ? (el) => el?.scrollIntoView?.({ block: "nearest" }) : undefined}
                // Down, not click: a click would take the focus from the text first.
                onMouseDown={(e) => { e.preventDefault(); choose(t); }}
                onMouseEnter={() => setAt(i)}
                className={`flex cursor-pointer items-baseline gap-2 px-2 py-1 ${
                  i === at ? "bg-sky-100" : ""}`}
              >
                <span className="text-slate-900">{name(t)}</span>
                <span className="text-slate-400">
                  {t.kind}{t.detail ? `, ${t.detail}` : ""}
                </span>
                {t.alias && <span className="ml-auto text-sky-800">{t.title}</span>}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

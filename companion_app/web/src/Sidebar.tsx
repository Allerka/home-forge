import { useEffect, useMemo, useState } from "react";
import type { Detail } from "./api";
import type { SidebarLabel } from "./api";
import { saveSidebar, sidebarChoices } from "./api";
import { joinMany, parseMany } from "./many";

type Row = { label: string; value: string };

const BOX =
  "rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500";

/*
 * The two pickers are declared here, outside the sidebar, and never inside it.
 * A component declared inside another is a new component on every render of
 * it, so React throws the old one away and builds another — and a `<select>`
 * that is thrown away closes its list. The page is re-rendered every half
 * minute by the backend health check, and the label list shut itself while
 * somebody was scrolling it.
 */

/** A select over a known list, with the current value kept and a way out. */
function Picker({
  value,
  options,
  closed,
  placeholder,
  typing,
  onTyping,
  onPick,
  className,
}: {
  value: string;
  options: string[];
  closed: boolean;
  placeholder: string;
  /** Whether a value off the list is being typed in instead. */
  typing: boolean;
  onTyping: (on: boolean) => void;
  onPick: (next: string) => void;
  className: string;
}) {
  const unknown = Boolean(value) && !options.includes(value);
  if (typing) {
    return (
      <input
        autoFocus
        value={value}
        placeholder={placeholder}
        onChange={(e) => onPick(e.target.value)}
        onBlur={() => onTyping(false)}
        className={`${className} ${BOX}`}
      />
    );
  }
  return (
    <select
      value={value}
      onChange={(e) =>
        e.target.value === "TYPE_IT_IN" ? onTyping(true) : onPick(e.target.value)
      }
      className={`${className} ${BOX}`}
    >
      <option value="">{placeholder}</option>
      {options.map((o) => (
        <option key={o} value={o}>
          {o}
        </option>
      ))}
      {unknown && (
        <option value={value}>
          {value}
          {closed ? " — not one World Anvil offers" : ""}
        </option>
      )}
      <option value="TYPE_IT_IN">Type something else…</option>
    </select>
  );
}

/** Several articles for one field: each a chip that can be taken off, and
 *  a list of the rest to add from. A single select could only ever hold
 *  one, and picking a second replaced the first. */
function MultiPicker({
  label,
  value,
  options,
  closed,
  typing,
  onTyping,
  onPick,
}: {
  label: string;
  value: string;
  options: string[];
  closed: boolean;
  typing: boolean;
  onTyping: (on: boolean) => void;
  onPick: (next: string) => void;
}) {
  const chosen = parseMany(value, options);
  const rest = options.filter((o) => !chosen.includes(o));
  const add = (title: string) => {
    const next = title.trim();
    if (next && !chosen.includes(next)) onPick(joinMany([...chosen, next]));
  };
  return (
    <div className={`flex flex-1 flex-wrap items-center gap-1 ${BOX}`}>
      {chosen.map((title) => (
        <span
          key={title}
          className={`flex items-center gap-1 rounded bg-slate-200 px-1.5 py-px ${
            closed && !options.includes(title) ? "text-amber-800" : "text-slate-800"
          }`}
        >
          {title}
          <button
            aria-label={`Remove ${title} from ${label}`}
            onClick={() => onPick(joinMany(chosen.filter((t) => t !== title)))}
            className="text-slate-500 hover:text-red-700"
          >
            ×
          </button>
        </span>
      ))}
      {typing ? (
        <input
          autoFocus
          aria-label={`Type an article for ${label}`}
          placeholder="A title, then Enter"
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              add(e.currentTarget.value);
              onTyping(false);
            } else if (e.key === "Escape") {
              onTyping(false);
            }
          }}
          onBlur={(e) => {
            add(e.currentTarget.value);
            onTyping(false);
          }}
          className="min-w-[10rem] flex-1 outline-none"
        />
      ) : (
        <select
          aria-label={`Add to ${label}`}
          value=""
          onChange={(e) => {
            if (e.target.value === "TYPE_IT_IN") onTyping(true);
            else add(e.target.value);
          }}
          className="min-w-[8rem] flex-1 bg-transparent text-slate-500 outline-none"
        >
          <option value="">{chosen.length ? "Add another…" : "Choose one or more…"}</option>
          {rest.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
          <option value="TYPE_IT_IN">Type something else…</option>
        </select>
      )}
    </div>
  );
}

/**
 * The Vital Statistics block, which feeds World Anvil's sidebar. These are short
 * values rather than prose, so they are edited as a table instead of a textarea.
 */
export default function Sidebar({
  slug,
  template,
  aside = [],
  rows,
  onSaved,
  onDirty,
  registerSave,
}: {
  slug: string;
  template: string;
  /** Labels this kind of article leaves empty on purpose: not offered for a
   *  new row, though a row that already has one keeps it. */
  aside?: string[];
  rows: Row[];
  onSaved: (detail: Detail) => void;
  onDirty?: (dirty: boolean) => void;
  /** Hands the page this panel's save while it holds unsaved rows, so the
   *  page's own Save saves them too; null when there is nothing to save. */
  registerSave?: (save: (() => Promise<void>) | null) => void;
}) {
  const [draft, setDraft] = useState<Row[] | null>(null);

  // Unsaved rows live here, not in the page above, so say when there are some.
  // Without this, leaving the article took them with it and said nothing.
  useEffect(() => {
    onDirty?.(draft !== null);
  }, [draft, onDirty]);
  const [busy, setBusy] = useState(false);
  const [labels, setLabels] = useState<SidebarLabel[]>([]);
  const current = draft ?? rows;

  // What this template's sidebar offers: which labels exist, and for each one
  // whether it takes free text or a value off a list.
  useEffect(() => {
    let live = true;
    sidebarChoices(template)
      .then((r) => live && setLabels(r.labels))
      .catch(() => live && setLabels([]));
    return () => {
      live = false;
    };
  }, [template]);

  const known = useMemo(
    () => new Map(labels.map((l) => [l.label.toLowerCase(), l])),
    [labels],
  );

  const [typing, setTyping] = useState<Set<string>>(new Set());
  // The row the cursor is in, whose field prompt shows under it. World Anvil's
  // editor shows a sidebar field's prompt only while that field is being
  // edited, and a prompt under every row would bury the values.
  const [focused, setFocused] = useState<number | null>(null);

  function spec(label: string) {
    return known.get(label.trim().toLowerCase());
  }

  /** A field a push writes itself: not composed into the panel, and not one
      World Anvil fills from the other article's side. */
  function sends(label: string) {
    const found = spec(label);
    return Boolean(found && !found.composed && !found.inverse);
  }

  /** Whether × on this row clears the field on World Anvil. */
  function clears(row: Row) {
    // Only a row the file holds: one added in this edit and never saved has
    // nothing on the site to clear, and goes outright.
    return sends(row.label) && rows.some((r) => r.label === row.label);
  }

  /** Where a row belongs on the published article. Anything the template does
      not know sinks to the bottom, keeping the order it was written in. */
  function position(label: string, index: number) {
    return spec(label)?.order ?? 9000 + index;
  }

  function freeText(slot: string, on: boolean) {
    setTyping((was) => {
      const next = new Set(was);
      if (on) next.add(slot);
      else next.delete(slot);
      return next;
    });
  }

  function edit(index: number, patch: Partial<Row>) {
    setDraft(current.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      onSaved(await saveSidebar(slug, draft));
      setDraft(null);
    } finally {
      setBusy(false);
    }
  }

  // The page's Save counts these rows among its unsaved changes, so it is
  // handed the way to save them, the current one each render.
  useEffect(() => {
    registerSave?.(draft ? save : null);
  });
  useEffect(() => () => registerSave?.(null), [registerSave]);

  return (
    <section className="border-b border-slate-200 bg-slate-50 px-6 py-3">
      <div className="mb-2 flex items-center gap-3">
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          Vital Statistics · sidebar
        </h3>
        <button
          onClick={() => setDraft([...current, { label: "", value: "" }])}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100"
        >
          Add row
        </button>
        <button
          onClick={() =>
            setDraft(
              [...current]
                .map((row, i) => ({ row, at: position(row.label, i) }))
                .sort((a, b) => a.at - b.at)
                .map(({ row }) => row),
            )
          }
          title="Put the rows in the order they appear on World Anvil"
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100"
        >
          Sort
        </button>
        {draft && (
          <>
            <button
              onClick={save}
              disabled={busy}
              className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy ? "Saving…" : "Save sidebar"}
            </button>
            <button
              onClick={() => setDraft(null)}
              className="text-xs text-slate-500 underline"
            >
              discard
            </button>
          </>
        )}
      </div>

      {current.length === 0 && (
        <p className="text-xs text-slate-500">No sidebar values yet.</p>
      )}

      <div className="space-y-1">
        {current.map((row, i) => (
          <div
            key={i}
            onFocus={() => setFocused(i)}
            onBlur={(e) => {
              // Moving between the boxes of one row keeps its prompt up.
              if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                setFocused((was) => (was === i ? null : was));
              }
            }}
          >
            <div className="flex gap-2">
              {/* The list suggests rather than restricts, and every box keeps a
                  way to type something it does not offer. Amber marks a label
                  that goes nowhere at all — Symbol and the rest have no World
                  Anvil field either, but they are composed into the sidebar
                  panel, so they are on the list and are not flagged. */}
              <Picker
                value={row.label}
                options={labels
                  .filter(
                    (l) =>
                      l.offered &&
                      (l.label === row.label || !aside.includes(l.label)) &&
                      // A field one row already holds is gone from the others. A
                      // second row on one field publishes nothing extra; it
                      // overwrites, and which row wins is not worth finding out.
                      (l.label === row.label ||
                        !current.some((r, j) => j !== i && r.label === l.label)),
                  )
                  .map((l) => l.label)}
                closed={false}
                placeholder="Label"
                typing={typing.has(`label-${i}`)}
                onTyping={(on) => freeText(`label-${i}`, on)}
                onPick={(next) => edit(i, { label: next })}
                className={`w-56 shrink-0 ${
                  row.label.trim() && !spec(row.label) ? "text-amber-700" : ""
                }`}
              />
              {(() => {
                const found = spec(row.label);
                const options = found?.options ?? [];
                if (found?.inverse) {
                  // Filled in on World Anvil from the other article's side, and
                  // refused if sent from here. Earth's Included Organizations
                  // stopped a whole push that way.
                  return (
                    <div className={`flex-1 ${BOX} bg-slate-100`}>
                      <span className="text-slate-600">{row.value || "—"}</span>
                      <span className="ml-2 text-amber-800">
                        · not sent from here; World Anvil fills this from {found.inverse}, so set it there
                      </span>
                    </div>
                  );
                }
                if (found?.multi && options.length) {
                  return (
                    <MultiPicker
                      label={row.label}
                      value={row.value}
                      options={options}
                      closed={Boolean(found.closed)}
                      typing={typing.has(`value-${i}`)}
                      onTyping={(on) => freeText(`value-${i}`, on)}
                      onPick={(next) => edit(i, { value: next })}
                    />
                  );
                }
                if (!options.length) {
                  return (
                    <input
                      value={row.value}
                      placeholder={
                        found?.composed
                          ? "Value · written into the sidebar panel"
                          : found?.multi
                            ? "Value, or several separated by /"
                            : "Value"
                      }
                      onChange={(e) => edit(i, { value: e.target.value })}
                      className={`flex-1 ${BOX}`}
                    />
                  );
                }
                return (
                  <Picker
                    value={row.value}
                    options={options}
                    closed={Boolean(found?.closed)}
                    placeholder="Value"
                    typing={typing.has(`value-${i}`)}
                    onTyping={(on) => freeText(`value-${i}`, on)}
                    onPick={(next) => edit(i, { value: next })}
                    className="flex-1"
                  />
                );
              })()}
              {/* A saved row on a field a push sends is emptied, which is what
                  clears it on World Anvil; the push then takes the row out.
                  The save keeps it that way whatever the editor sends, so an
                  emptied one has nothing more to remove. */}
              {clears(row) && !row.value.trim() ? (
                <span className="w-[26px] shrink-0" />
              ) : (
                <button
                  onClick={() =>
                    clears(row)
                      ? edit(i, { value: "" })
                      : setDraft(current.filter((_, j) => j !== i))
                  }
                  title={
                    clears(row)
                      ? "Remove this row. The next push clears it on World Anvil."
                      : "Remove this row"
                  }
                  className="rounded border border-slate-300 bg-white px-2 text-xs text-slate-500 hover:bg-slate-100"
                >
                  ×
                </button>
              )}
            </div>
            {!row.value.trim() && clears(row) && (
              <p className="ml-[14.5rem] mt-0.5 mb-1 text-[11px] leading-snug text-amber-700">
                Removed · the next push clears {row.label} on World Anvil, then
                takes this row out.
              </p>
            )}
            {focused === i && spec(row.label)?.hint && (
              // Under the value box: past the label's w-56 and the gap-2 beside it.
              <p className="ml-[14.5rem] mt-0.5 mb-1 text-[11px] leading-snug text-slate-500">
                {spec(row.label)?.hint}
              </p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

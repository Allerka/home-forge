import { useEffect, useMemo, useState } from "react";
import type { Detail } from "./api";
import type { SidebarLabel } from "./api";
import { saveSidebar, sidebarChoices } from "./api";

type Row = { label: string; value: string };

/**
 * The Vital Statistics block, which feeds World Anvil's sidebar. These are short
 * values rather than prose, so they are edited as a table instead of a textarea.
 */
export default function Sidebar({
  slug,
  template,
  rows,
  onSaved,
  onDirty,
}: {
  slug: string;
  template: string;
  rows: Row[];
  onSaved: (detail: Detail) => void;
  onDirty?: (dirty: boolean) => void;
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

  function spec(label: string) {
    return known.get(label.trim().toLowerCase());
  }

  /** Where a row belongs on the published article. Anything the template does
      not know sinks to the bottom, keeping the order it was written in. */
  function position(label: string, index: number) {
    return spec(label)?.order ?? 9000 + index;
  }

  function freeText(slot: string, on: boolean) {
    setTyping((was) => {
      const next = new Set(was);
      on ? next.add(slot) : next.delete(slot);
      return next;
    });
  }

  const BOX =
    "rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500";

  /** A select over a known list, with the current value kept and a way out. */
  function Picker({
    slot,
    value,
    options,
    closed,
    placeholder,
    onPick,
    className,
  }: {
    slot: string;
    value: string;
    options: string[];
    closed: boolean;
    placeholder: string;
    onPick: (next: string) => void;
    className: string;
  }) {
    const unknown = Boolean(value) && !options.includes(value);
    if (typing.has(slot)) {
      return (
        <input
          autoFocus
          value={value}
          placeholder={placeholder}
          onChange={(e) => onPick(e.target.value)}
          onBlur={() => freeText(slot, false)}
          className={`${className} ${BOX}`}
        />
      );
    }
    return (
      <select
        value={value}
        onChange={(e) =>
          e.target.value === "TYPE_IT_IN" ? freeText(slot, true) : onPick(e.target.value)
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
          <div key={i} className="flex gap-2">
            {/* The list suggests rather than restricts, and every box keeps a
                way to type something it does not offer. Amber marks a label
                that goes nowhere at all — Symbol and the rest have no World
                Anvil field either, but they are composed into the sidebar
                panel, so they are on the list and are not flagged. */}
            <Picker
              slot={`label-${i}`}
              value={row.label}
              options={labels
                .filter(
                  (l) =>
                    l.offered &&
                    // A field one row already holds is gone from the others. A
                    // second row on one field publishes nothing extra; it
                    // overwrites, and which row wins is not worth finding out.
                    (l.label === row.label ||
                      !current.some((r, j) => j !== i && r.label === l.label)),
                )
                .map((l) => l.label)}
              closed={false}
              placeholder="Label"
              onPick={(next) => edit(i, { label: next })}
              className={`w-56 shrink-0 ${
                row.label.trim() && !spec(row.label) ? "text-amber-700" : ""
              }`}
            />
            {(() => {
              const found = spec(row.label);
              const options = found?.options ?? [];
              if (!options.length) {
                return (
                  <input
                    value={row.value}
                    placeholder={
                      found?.composed
                        ? "Value · written into the sidebar panel"
                        : "Value"
                    }
                    onChange={(e) => edit(i, { value: e.target.value })}
                    className={`flex-1 ${BOX}`}
                  />
                );
              }
              return (
                <Picker
                  slot={`value-${i}`}
                  value={row.value}
                  options={options}
                  closed={Boolean(found?.closed)}
                  placeholder={found?.multi ? "Value, or several separated by /" : "Value"}
                  onPick={(next) => edit(i, { value: next })}
                  className="flex-1"
                />
              );
            })()}
            <button
              onClick={() => setDraft(current.filter((_, j) => j !== i))}
              title="Remove this row"
              className="rounded border border-slate-300 bg-white px-2 text-xs text-slate-500 hover:bg-slate-100"
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}

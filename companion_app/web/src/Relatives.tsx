import { useCallback, useEffect, useMemo, useState } from "react";
import type { Entity, LineageAbout, Relative } from "./api";
import { lineageAbout, pullLineage, readable, setParents, setSpouses } from "./api";

/**
 * The parents World Anvil holds for this article, and setting them.
 *
 * These live on the site rather than in the canon file. They are set in the
 * character relationships panel, which also holds spouses, siblings and
 * children — and the API returns none of those three at any granularity, so
 * parents are the part of that panel this can reach.
 *
 * Editing writes straight to World Anvil, which is unlike everything else in
 * this editor and is the honest arrangement here: there is no local value to
 * save, so there is nothing to push and nothing that could go stale. Each
 * change is one request, read back before it is called done.
 */
const SLOTS: { key: string; label: string; name: string }[] = [
  // `label` is what an empty slot calls itself; `name` is what it answers to,
  // and has to differ between the two biological slots or nothing reading the
  // page aloud can tell them apart.
  { key: "parentBiological1", label: "parent", name: "First parent" },
  { key: "parentBiological2", label: "parent", name: "Second parent" },
  { key: "parentAdopting1", label: "adoptive parent", name: "First adoptive parent" },
  { key: "parentAdopting2", label: "adoptive parent", name: "Second adoptive parent" },
  { key: "parentSurrogate", label: "surrogate parent", name: "Surrogate parent" },
];

export default function Relatives({
  slug,
  relatives,
  people,
  onOpen,
  onChanged,
}: {
  slug: string;
  relatives: Relative[];
  /** Everyone who could be a parent: the entities on World Anvil. */
  people: Entity[];
  onOpen: (slug: string) => void;
  /** Called after a write, so the reading above is taken again. */
  onChanged: (next: Relative[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kin, setKin] = useState<LineageAbout | null>(null);
  const [reading, setReading] = useState(false);

  // Children and co-parents come from the cached reading of everybody's
  // parents, because World Anvil returns neither and both are the parent
  // links read from the other end.
  const readKin = useCallback(() => {
    lineageAbout(slug).then(setKin).catch(() => setKin(null));
  }, [slug]);
  useEffect(readKin, [readKin]);

  async function refill() {
    setReading(true);
    setError(null);
    try {
      await pullLineage();
      readKin();
    } catch (e) {
      setError(readable(e));
    } finally {
      setReading(false);
    }
  }

  const held = useMemo(
    () => new Map(relatives.map((r) => [r.key, r])),
    [relatives],
  );

  // Nobody is their own parent. The backend refuses it either way, but an
  // article offering itself in the list is a question that should not be asked.
  const choices = useMemo(
    () => people.filter((p) => p.slug !== slug),
    [people, slug],
  );

  // The empty adoptive and surrogate slots are noise on the great majority of
  // articles, so they appear once something is in one, or once asked for.
  const used = SLOTS.filter((s) => held.has(s.key));
  const shown = open
    ? SLOTS
    : used.length
      ? used
      : [];

  async function write(key: string, target: string | null) {
    setBusy(key);
    setError(null);
    try {
      const result = await setParents(slug, { [key]: target });
      onChanged(result.relatives);
      readKin();
      if (!result.verified) {
        setError("World Anvil took the change but did not keep it.");
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  // A marriage goes the other way from everything else on this row: it is
  // written into the file rather than to the site, because World Anvil
  // returns no spouse at any granularity and there is nowhere to send it.
  const married = kin?.spouses ?? [];

  async function marry(was: string | null, to: string | null) {
    setBusy("spouses");
    setError(null);
    try {
      const mine = (kin?.spouses ?? []).map((s) => s.slug);
      const next = was === null
        ? [...mine, to!]
        : mine.map((s) => (s === was ? to : s)).filter((s): s is string => !!s);
      await setSpouses(slug, [...new Set(next)]);
      readKin();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  if (!open && shown.length === 0 && married.length === 0) {
    return (
      <div className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px]">
        <button onClick={() => setOpen(true)} className="text-slate-500 underline">
          add a parent or a spouse
        </button>
        <span className="ml-2 text-slate-400">
          · parents live on World Anvil, spouses in this file
        </span>
      </div>
    );
  }

  return (
    <div className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px]">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium text-slate-500">
          {used.length === 1 ? "Parent" : "Parents"}
        </span>

        {shown.map((slot) => {
          const one = held.get(slot.key);
          return (
            <span key={slot.key} className="flex items-baseline gap-1">
              <select
                aria-label={slot.name}
                value={one?.slug ?? ""}
                disabled={busy === slot.key}
                onChange={(e) => void write(slot.key, e.target.value || null)}
                className="max-w-[12rem] rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
              >
                <option value="">
                  {busy === slot.key ? "sending…" : `(no ${slot.label})`}
                </option>
                {/* A parent the corpus does not carry cannot be picked, so it
                    is offered as itself rather than vanishing from the list. */}
                {one && !one.slug && <option value="">{one.title} (not an entity here)</option>}
                {choices.map((p) => (
                  <option key={p.slug} value={p.slug}>
                    {p.title}
                  </option>
                ))}
              </select>
              {one?.slug && (
                <button
                  onClick={() => onOpen(one.slug!)}
                  title={`Open ${one.title}`}
                  className="text-sky-700 hover:underline"
                >
                  open
                </button>
              )}
            </span>
          );
        })}

        {!open && (
          <button onClick={() => setOpen(true)} className="text-slate-500 underline">
            more
          </button>
        )}
        <span className="ml-auto text-slate-400">
          written straight to World Anvil · not held in this file
        </span>
      </div>

      {(married.length > 0 || open) && (
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="font-medium text-slate-500">
            {married.length === 1 ? "Spouse" : "Spouses"}
          </span>
          {married.map((one) => (
            <span key={one.slug} className="flex items-baseline gap-1">
              <select
                aria-label={`Married to ${one.title}`}
                value={one.slug}
                disabled={busy === "spouses"}
                onChange={(e) => void marry(one.slug, e.target.value || null)}
                className="max-w-[12rem] rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
              >
                <option value="">(remove)</option>
                {choices.map((p) => (
                  <option key={p.slug} value={p.slug}>{p.title}</option>
                ))}
              </select>
              <button
                onClick={() => onOpen(one.slug)}
                title={`Open ${one.title}`}
                className="text-sky-700 hover:underline"
              >
                open
              </button>
            </span>
          ))}
          <select
            aria-label="Add a spouse"
            value=""
            disabled={busy === "spouses"}
            onChange={(e) => e.target.value && void marry(null, e.target.value)}
            className="max-w-[12rem] rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
          >
            <option value="">
              {busy === "spouses" ? "saving…" : "(add a spouse)"}
            </option>
            {choices
              .filter((p) => !married.some((m) => m.slug === p.slug))
              .map((p) => (
                <option key={p.slug} value={p.slug}>{p.title}</option>
              ))}
          </select>
          <span className="ml-auto text-slate-400">
            kept in this file · World Anvil sends none back
          </span>
        </div>
      )}
      {(kin?.children?.length || kin?.coParents?.length) ? (
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          {(kin.coParents ?? []).map((with_) => (
            <span key={with_.slug} className="text-slate-600">
              <span className="font-medium text-slate-500">With </span>
              <button
                onClick={() => onOpen(with_.slug)}
                className="text-sky-700 hover:underline"
              >
                {with_.title}
              </button>
              <span className="text-slate-400">
                {" "}· {with_.children.length}{" "}
                {with_.children.length === 1 ? "child" : "children"}
              </span>
            </span>
          ))}
          {(kin.children?.length ?? 0) > 0 && (
            <>
              <span className="font-medium text-slate-500">
                {kin.children!.length === 1 ? "Child" : "Children"}
              </span>
              {kin.children!.map((child) => (
                <button
                  key={child.slug}
                  onClick={() => onOpen(child.slug)}
                  className="text-sky-700 hover:underline"
                >
                  {child.title}
                </button>
              ))}
            </>
          )}
          <span className="ml-auto text-slate-400" title={`Read ${kin.read}`}>
            worked out from the lineage ·{" "}
            <button onClick={() => void refill()} className="underline">
              {reading ? "reading…" : "read it again"}
            </button>
          </span>
        </div>
      ) : kin && kin.read === null ? (
        <p className="mt-1 text-slate-400">
          Children and partners come from reading every person once.{" "}
          <button onClick={() => void refill()} className="underline">
            {reading ? "reading…" : "read the lineage"}
          </button>
        </p>
      ) : null}
      {error && <p className="mt-1 text-red-700">{error}</p>}
    </div>
  );
}

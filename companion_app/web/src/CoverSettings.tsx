import { useEffect, useState } from "react";
import type { CoversResult, CoversStatus, PublishJob } from "./api";
import { coversStatus, readable, saveCovers } from "./api";

/**
 * The cover each template's articles carry on World Anvil.
 *
 * The pictures are uploaded in the editor, since the image endpoint cannot take
 * a file. This holds which uploaded picture is the cover of which template, and
 * one press gives every article without a cover of its own the one chosen for
 * it. An article that already has a different cover of its own is left alone.
 */
export default function CoverSettings({ job, busy, onStart }: {
  job: PublishJob | null;
  busy: boolean;
  onStart: () => void;
}) {
  const [status, setStatus] = useState<CoversStatus | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const ours = job?.kind === "covers";
  const finished = ours && !job.running ? job.id : "";

  useEffect(() => {
    let wanted = true;
    coversStatus()
      .then((s) => {
        if (!wanted) return;
        setStatus(s);
        setDrafts(Object.fromEntries(
          s.templates.map((t) => [t.template, t.id ? String(t.id) : ""])));
      })
      .catch((e) => wanted && setError(readable(e)));
    return () => {
      wanted = false;
    };
  }, [finished]);

  // A reply of another shape is shown as nothing rather than crashing the page.
  if (!status || !Array.isArray(status.templates) || !status.counts || !status.library) {
    return error ? <p className="mt-4 text-xs text-red-700">{error}</p> : null;
  }

  const dirty = status.templates.some((t) => (drafts[t.template] ?? "") !== (t.id ? String(t.id) : ""));
  const ready = status.counts.ready ?? 0;
  const result = ours && !job.running ? (job.result as CoversResult | null) : null;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const byTemplate: Record<string, number | null> = {};
      for (const t of status!.templates) {
        const text = (drafts[t.template] ?? "").trim();
        byTemplate[t.template] = text ? Number(text) : null;
      }
      setStatus(await saveCovers(byTemplate));
    } catch (e) {
      setError(readable(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <details className="mt-4 rounded border border-sky-200 bg-sky-50 p-3 text-xs">
      <summary className="cursor-pointer text-slate-700">
        <strong>Covers by template.</strong>{" "}
        {(status.counts.set ?? 0)} article{(status.counts.set ?? 0) === 1 ? "" : "s"} show their
        template's cover on World Anvil
        {ready > 0 && `; ${ready} more are waiting to be set`}
        {(status.counts.own ?? 0) > 0 &&
          `; ${status.counts.own} keep a different cover chosen for them`}
        {(status.counts.unmapped ?? 0) > 0 &&
          `; ${status.counts.unmapped} use the default cover, since their template has none assigned`}
        .
      </summary>
      <p className="my-2 text-slate-600">
        Enter the numeric id of an uploaded picture (see the Pictures page) against each template.
        Nothing is sent until you press the button below.
      </p>
      <table className="mb-2">
        <tbody>
          {status.templates.map((t) => {
            const typed = (drafts[t.template] ?? "").trim();
            const known = !typed || !Object.keys(status.library).length || typed in status.library;
            return (
              <tr key={t.template}>
                <td className="pr-3 text-slate-800">{t.template}</td>
                <td className="pr-3 text-slate-500">{t.articles}</td>
                <td className="pr-2">
                  <input
                    value={drafts[t.template] ?? ""}
                    onChange={(e) => setDrafts({ ...drafts, [t.template]: e.target.value })}
                    inputMode="numeric"
                    className={`w-28 rounded border px-1 py-0.5 ${known ? "border-slate-300" : "border-red-400"}`}
                  />
                </td>
                <td className="text-slate-500">
                  {typed && status.library[typed] ? status.library[typed] : !known ? "not in the library" : ""}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="flex gap-2">
        <button
          onClick={() => void save()}
          disabled={!dirty || saving}
          className="rounded border border-sky-800 px-3 py-1 font-medium text-sky-900 disabled:border-slate-300 disabled:text-slate-400"
        >
          {saving ? "Saving…" : "Save"}
        </button>
        <button
          onClick={onStart}
          disabled={busy || dirty || ready === 0}
          className="rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
        >
          {ours && job.running ? "Setting covers…" : `Set ${ready} cover${ready === 1 ? "" : "s"}`}
        </button>
      </div>
      {error && <p className="mt-2 text-red-700">{error}</p>}
      {result && (
        <div className="mt-2 space-y-1">
          <p className="text-emerald-800">
            Set {result.set.length}
            {result.already.length > 0 && `, ${result.already.length} already in place`}
            {result.kept.length > 0 && `, ${result.kept.length} kept their own`}.
          </p>
          {result.failed.map((r) => (
            <p key={r.slug} className="text-red-800">
              <span className="font-medium">{r.title}</span>: {r.reason}
            </p>
          ))}
        </div>
      )}
    </details>
  );
}

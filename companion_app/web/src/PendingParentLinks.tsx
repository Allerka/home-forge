import { useEffect, useState } from "react";
import type { PendingParents, PublishJob, QueuedParentsResult } from "./api";
import { pendingParents, readable } from "./api";

/**
 * Parent links a lineage queued before its articles reached World Anvil.
 *
 * A parent link can only name an article the site already has, so a family
 * added to the corpus in one go waits here until Send all has created it, and
 * then goes out with one press. Each link leaves the queue once the site holds
 * it; a slot already naming somebody else is left alone and listed.
 */
export default function PendingParentLinks({ job, busy, onStart }: {
  job: PublishJob | null;
  busy: boolean;
  onStart: () => void;
}) {
  const [queue, setQueue] = useState<PendingParents | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ours = job?.kind === "parents";
  const finished = ours && !job.running ? job.id : "";
  const created = job?.kind === "create" && !job.running ? job.id : "";

  // Read on arrival, and again when a linking job ends, since it took links
  // off the queue and creating articles makes more of them ready.
  useEffect(() => {
    let wanted = true;
    pendingParents()
      .then((q) => wanted && setQueue(q))
      .catch((e) => wanted && setError(readable(e)));
    return () => {
      wanted = false;
    };
  }, [finished, created]);

  if (!Array.isArray(queue?.rows) || queue.rows.length === 0) return null;
  const result = ours && !job.running ? (job.result as QueuedParentsResult | null) : null;

  return (
    <div className="mt-4 rounded border border-violet-200 bg-violet-50 p-3 text-xs">
      <p className="mb-2 text-slate-700">
        <strong>
          {queue.rows.length} parent link{queue.rows.length === 1 ? "" : "s"} queued.
        </strong>{" "}
        {queue.ready} can be set now
        {queue.waiting > 0 &&
          `; ${queue.waiting} wait until their articles are on World Anvil`}
        {queue.missing > 0 && `; ${queue.missing} name an article the corpus no longer has`}
        .
      </p>
      <button
        onClick={onStart}
        disabled={busy || queue.ready === 0}
        className="rounded bg-violet-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
      >
        {ours && job.running ? "Linking…" : `Set ${queue.ready} parent link${queue.ready === 1 ? "" : "s"}`}
      </button>
      {error && <p className="mt-2 text-red-700">{error}</p>}
      {result && (
        <div className="mt-2 space-y-1">
          <p className="text-emerald-800">
            Set {result.set.length}
            {result.already.length > 0 && `, ${result.already.length} already in place`}.
          </p>
          {[...result.conflicts, ...result.failed].map((r) => (
            <p key={`${r.slug}-${r.key}`} className="text-red-800">
              <span className="font-medium">{r.title}</span> → {r.parentTitle}: {r.reason}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

import type { Working as Work } from "./api";

/** What the strip calls each kind of work, while it runs and once it ends. */
const SAID: Record<string, { doing: string; ended: string }> = {
  check: { doing: "Checking", ended: "The check has finished." },
  look: { doing: "Reading what moved on World Anvil", ended: "The reading of what moved has finished." },
  pull: { doing: "Pulling", ended: "The pull has finished." },
  push: { doing: "Pushing", ended: "The push has finished." },
  create: { doing: "Creating", ended: "Creating has finished." },
  sync: { doing: "Comparing with World Anvil", ended: "The comparison with World Anvil has finished." },
  settle: { doing: "Settling differences", ended: "Settling the differences has finished." },
};

/** The jobs the Sync page runs, which it shows rather than Publish. */
export const SYNCING = new Set(["sync", "settle"]);

/**
 * Long work still going on the backend, shown on whichever screen is open.
 *
 * A check, a push, a pull or a picture reading goes on after its page is
 * left, which is the point of running it there. Without this, leaving the
 * page left no sign that anything was still happening — or that it had
 * finished, and had something to show.
 */
export default function Working({
  working,
  ended,
  onOpen,
  onDismiss,
}: {
  /** What is running, less whatever the open page already shows. */
  working: Work[];
  /** A publish job that finished while its page was closed. */
  ended: string | null;
  /** `kind` says which page: a sync opens its own, the rest Publish. */
  onOpen: (what: Work["what"], kind?: string) => void;
  onDismiss: () => void;
}) {
  if (working.length === 0 && !ended) return null;
  return (
    <div className="border-b border-sky-200 bg-sky-50 px-6 py-1.5 text-xs text-sky-900">
      {working.map((w) => {
        const doing = w.what === "pictures"
          ? `Reading pictures${w.kind ? ` (${w.kind})` : ""}`
          : SAID[w.kind]?.doing ?? "Working";
        const pct = w.total > 0 ? (w.done / w.total) * 100 : 0;
        return (
          <div key={w.what} className="flex items-center gap-3 py-0.5">
            <span className="shrink-0 font-medium">{doing}</span>
            <span className="tabular-nums text-sky-700">
              {w.total > 0 ? `${w.done} of ${w.total}` : "starting"}
              {w.stopping ? " · stopping" : w.now ? ` · ${w.now}` : ""}
            </span>
            <div className="h-1 w-32 shrink-0 overflow-hidden rounded bg-sky-200">
              <div className="h-full bg-sky-700 transition-all duration-200"
                style={{ width: `${pct}%` }} />
            </div>
            <button onClick={() => onOpen(w.what, w.kind)} className="ml-auto underline">
              {w.what === "pictures" ? "open Pictures"
                : SYNCING.has(w.kind) ? "open Sync" : "open Publish"}
            </button>
          </div>
        );
      })}
      {ended && working.every((w) => w.what !== "publish") && (
        <div className="flex items-center gap-3 py-0.5">
          <span className="font-medium">
            {SAID[ended]?.ended ?? "The publish job has finished."}
          </span>
          <button onClick={() => onOpen("publish", ended)} className="underline">
            see what it found
          </button>
          <button onClick={onDismiss} className="ml-auto text-sky-700 underline">
            dismiss
          </button>
        </div>
      )}
    </div>
  );
}

import { useState } from "react";
import type { PublishStatus } from "./api";
import { createOnWorldAnvil, publishPush, publishStatus } from "./api";

/**
 * Publishing is two deliberate steps. Checking reads the live article and shows
 * which fields differ; only then does a second press send anything. Nothing
 * leaves the machine on the strength of one click.
 */
export default function Publish({
  slug,
  title,
  onPushed,
}: {
  slug: string;
  title: string;
  onPushed: () => void;
}) {
  const [plan, setPlan] = useState<PublishStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<PublishStatus | null>(null);
  const [created, setCreated] = useState<{ wa_id: string; state: string } | null>(null);

  async function createArticle() {
    if (
      !window.confirm(
        `Create "${title}" on World Anvil as a private draft?\n\n` +
          "It will not be visible on the live world until you publish it there.",
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await createOnWorldAnvil(slug, title);
      setCreated(result);
      setPlan(null);
      onPushed();
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      setPlan(await publishStatus(slug));
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    setBusy(true);
    setError(null);
    try {
      const result = await publishPush(slug);
      setDone(result);
      setPlan(null);
      onPushed();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="border-b border-slate-200 bg-slate-50 px-6 py-3">
      <div className="flex items-center gap-3">
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          World Anvil
        </h3>
        <button
          onClick={check}
          disabled={busy}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100 disabled:opacity-50"
        >
          {busy && !plan ? "Checking…" : "Check for changes"}
        </button>
        {plan?.url && (
          <a
            href={plan.url}
            target="_blank"
            rel="noreferrer"
            className="text-xs text-sky-700 underline"
          >
            open article
          </a>
        )}
        {plan?.state && (
          <span className="text-xs text-slate-500">{plan.state}</span>
        )}
      </div>

      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}

      {plan && !plan.tracked && (
        <div className="mt-2 text-xs">
          <p className="mb-2 text-slate-600">{plan.reason}</p>
          <button
            onClick={createArticle}
            disabled={busy}
            className="rounded bg-slate-800 px-3 py-1 font-medium text-white disabled:opacity-50"
          >
            {busy ? "Creating…" : "Create on World Anvil"}
          </button>
        </div>
      )}

      {created && (
        <p className="mt-2 text-xs text-emerald-800">
          Created as a {created.state} draft, article{" "}
          <span className="font-mono">{created.wa_id.slice(0, 8)}</span>. It stays
          off the live world until you publish it there.
        </p>
      )}

      {plan?.conflict && (
        <div className="mt-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900">
          <strong>Changed on World Anvil since this copy was read.</strong> Pushing
          would overwrite that edit, so it is refused. Re-read the article first.
          <div className="mt-1 font-mono text-[11px]">
            here {plan.conflict.cached} · live {plan.conflict.live}
          </div>
        </div>
      )}

      {plan?.tracked && !plan.conflict && (
        <div className="mt-2 text-xs">
          {plan.changed && plan.changed.length > 0 ? (
            <>
              <p className="mb-1 text-slate-700">
                {plan.changed.length} field
                {plan.changed.length === 1 ? "" : "s"} differ, {plan.unchanged} match:
              </p>
              <ul className="mb-2 space-y-0.5 font-mono text-[11px] text-slate-600">
                {plan.changed.map((c) => (
                  <li key={c.key}>
                    {c.key} · live {c.remote} → local {c.local} chars
                  </li>
                ))}
              </ul>
              <button
                onClick={send}
                disabled={busy}
                className="rounded bg-amber-700 px-3 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Pushing…" : `Push ${plan.changed.length} field${plan.changed.length === 1 ? "" : "s"}`}
              </button>
            </>
          ) : (
            <p className="text-slate-600">
              Every field matches the live article. Nothing to push.
            </p>
          )}
        </div>
      )}

      {plan?.tracked &&
        ((plan.sidebarLinkFields?.length ?? 0) > 0 ||
          (plan.sidebarUnknown?.length ?? 0) > 0) && (
          <div className="mt-2 text-[11px] text-slate-500">
            {(plan.sidebarLinkFields?.length ?? 0) > 0 && (
              <p>
                Sidebar rows World Anvil links by article rather than text, so
                they are not sent: {plan.sidebarLinkFields!.join(", ")}
              </p>
            )}
            {(plan.sidebarUnknown?.length ?? 0) > 0 && (
              <p>
                Sidebar rows naming no World Anvil field:{" "}
                {plan.sidebarUnknown!.join(", ")}
              </p>
            )}
          </div>
        )}

      {done && (
        <p className="mt-2 text-xs text-emerald-800">
          {done.pushed && done.pushed.length > 0
            ? `Pushed ${done.pushed.length} field${done.pushed.length === 1 ? "" : "s"}${
                done.verified ? " and verified on the site." : "."
              }`
            : "Nothing needed pushing."}
          {done.failed && done.failed.length > 0 && (
            <span className="text-red-700">
              {" "}
              {done.failed.length} did not land: {done.failed.join(", ")}
            </span>
          )}
        </p>
      )}
    </section>
  );
}

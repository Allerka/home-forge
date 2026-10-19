import { useState } from "react";
import type { Created, PublishStatus, PullStatus } from "./api";
import { HomepageNote } from "./HomepageList";
import {
  categoriesToMake,
  confirmCategories,
  createOnWorldAnvil,
  ensureCategory,
  publishPush,
  publishStatus,
  pullApply,
  pullStatus,
  readable,
} from "./api";

/**
 * Publishing is two deliberate steps. Checking reads the live article and shows
 * which fields differ; only then does a second press send anything. Nothing
 * leaves the machine on the strength of one click.
 */
export default function Publish({
  slug,
  title,
  goesAs = { state: "private", draft: true },
  onPushed,
}: {
  slug: string;
  title: string;
  /** How the file says it goes onto World Anvil when created. */
  goesAs?: { state: string; draft: boolean };
  onPushed: () => void;
}) {
  const [plan, setPlan] = useState<PublishStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<PublishStatus | null>(null);
  const [created, setCreated] = useState<Created | null>(null);
  const [incoming, setIncoming] = useState<PullStatus | null>(null);
  const [tookIn, setTookIn] = useState<PullStatus | null>(null);

  async function createArticle() {
    if (
      !window.confirm(
        `Create "${title}" on World Anvil, ${goesAs.state}` +
          `${goesAs.draft ? " and as a Draft" : ", not a Draft"}?\n\n` +
          (goesAs.state === "public" && !goesAs.draft
            ? "Readers can see it once the world itself is public."
            : "Readers will not see it until it is public and out of Draft.") +
          categoriesToMake(plan?.newCategories ?? []),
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
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  // A category the check could not send because World Anvil lacks it. Made
  // only when the author says the path is meant, then checked again, so the
  // category goes out with the next push like any other pending property.
  async function makeCategory(path: string, levels: string[]) {
    if (!confirmCategories(levels)) return;
    setBusy(true);
    setError(null);
    try {
      await ensureCategory(path);
    } catch (e) {
      setError(readable(e));
      setBusy(false);
      return;
    }
    setBusy(false);
    await check();
  }

  async function check() {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const found = await publishStatus(slug);
      setPlan(found);
      // Finding everything in order can itself change what the list shows:
      // an entity whose hash had drifted while its text matched the site is
      // no longer marked as changed.
      if (found.recorded) onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  // The other direction. An article edited in the World Anvil editor is the
  // newer copy, and reading it back is the only way to keep writing here
  // without losing what was done there.
  async function look() {
    setBusy(true);
    setError(null);
    setTookIn(null);
    try {
      setIncoming(await pullStatus(slug));
      setPlan(null);
      setDone(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  async function take(count: number) {
    if (
      !window.confirm(
        `Write ${count} field${count === 1 ? "" : "s"} from World Anvil into ${title}?\n\n` +
          "The local text in those fields is replaced. Everything else in the " +
          "file is left alone, and the entity is committed afterwards.",
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await pullApply(slug);
      setTookIn(result);
      setIncoming(null);
      onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  async function send(force = false) {
    if (
      force &&
      !window.confirm(
        `${title} has changed on World Anvil since this copy was read.\n\n` +
          "Pushing anyway replaces what is there with the local copy. The live " +
          "article is saved to companion_app/schemas/overwritten/ first.\n\n" +
          "Overwrite it?",
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await publishPush(slug, force);
      setDone(result);
      setPlan(null);
      onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  // A push sends differing body fields and any sidebar link whose target has
  // moved, so both count towards whether there is anything to send.
  const movingLinks = (plan?.sidebarLinks ?? []).filter((r) => r.differs).length;
  const panel = plan?.sidebarPanel;
  const movingPanel = panel?.differs && panel?.safe ? 1 : 0;
  const metadata = (plan?.metadata ?? []).filter((m) => !m.problem);
  const refused = (plan?.metadata ?? []).filter((m) => m.problem);
  const pending =
    (plan?.changed?.length ?? 0) + movingLinks + movingPanel + metadata.length;

  const arriving = [
    ...(incoming?.sections ?? []),
    ...(incoming?.rows ?? []),
    ...(incoming?.metadata ?? []),
  ];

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
          {busy && !plan ? "Checking…" : "Check what I'd send"}
        </button>
        <button
          onClick={look}
          disabled={busy}
          title="Read the live article and show what it holds that the file does not. Writing it in is a second press."
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100 disabled:opacity-50"
        >
          {busy && !incoming ? "Reading…" : "See what's different"}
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
          Created {created.state}
          {created.draft === false ? ", not a Draft" : " and as a Draft"}, article{" "}
          <span className="font-mono">{created.wa_id.slice(0, 8)}</span>.
          {created.categoriesMade && created.categoriesMade.length > 0 &&
            ` Made first: ${created.categoriesMade.join(", ")}.`}
          {created.pushed && created.pushed.length > 0 &&
            ` Sent with it: ${created.pushed.join(", ")}.`}
          {created.failed && created.failed.length > 0 && (
            <span className="text-red-700">
              {" "}Did not land: {created.failed.join(", ")}.
            </span>
          )}
          {created.reason && (
            <span className="text-red-700">
              {" "}The rest was not sent: {created.reason} Check it again to
              send it.
            </span>
          )}
          <HomepageNote result={created.homepage} />
        </p>
      )}

      {plan?.conflict && (
        <div className="mt-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900">
          <strong>Changed on World Anvil since this copy was read.</strong> Pushing
          would overwrite that edit, so it is refused. Re-read the article first.
          <div className="mt-1 font-mono text-[11px]">
            here {plan.conflict.cached} · live {plan.conflict.live}
          </div>
          {/* Opening an article in the editor is enough to move it, and that
              alone has cleared a field the API had set, so the conflict is not
              always somebody's work to protect. */}
          <div className="mt-2 flex gap-2">
            <button
              onClick={() => void send(true)}
              disabled={busy}
              className="rounded border border-amber-400 bg-white px-2 py-0.5 text-[11px] font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
            >
              {busy ? "Pushing…" : "Push anyway, keeping a copy"}
            </button>
            {/* The other way out of the same conflict: the edit on the site is
                the one worth keeping, so take it rather than overwrite it. */}
            <button
              onClick={look}
              disabled={busy}
              className="rounded border border-amber-400 bg-white px-2 py-0.5 text-[11px] font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
            >
              Pull the site's version instead
            </button>
          </div>
        </div>
      )}

      {incoming && !incoming.tracked && (
        <p className="mt-2 text-xs text-slate-600">{incoming.reason}</p>
      )}

      {incoming?.tracked && (
        <div className="mt-2 rounded border border-sky-200 bg-sky-50 p-2 text-xs">
          {arriving.length > 0 ? (
            <>
              <p className="mb-1 text-slate-700">
                World Anvil holds {arriving.length} field
                {arriving.length === 1 ? "" : "s"} the file does not, last saved
                there {incoming.updateDate?.slice(0, 16)}:
              </p>
              <ul className="mb-2 space-y-0.5 font-mono text-[11px] text-slate-600">
                {(incoming.sections ?? []).map((s) => (
                  <li key={s.key}>
                    {s.label} · section · here {s.local} → site {s.live} chars
                  </li>
                ))}
                {(incoming.rows ?? []).map((r) => (
                  <li key={r.key}>
                    {r.label} · row · {r.value.slice(0, 60)}
                    {r.value.length > 60 ? "…" : ""}
                  </li>
                ))}
                {(incoming.metadata ?? []).map((m) => (
                  <li key={m.key}>
                    {m.label} · {m.local || "none"} → {m.live}
                  </li>
                ))}
              </ul>
              {(incoming.uncommitted?.length ?? 0) > 0 && (
                <p className="mb-2 rounded border border-amber-300 bg-amber-50 p-2 text-[11px] text-amber-900">
                  This entity has changes git has not seen yet. A copy of the
                  file is saved under{" "}
                  <span className="font-mono">schemas/pulled-over/</span> before
                  anything is written.
                </p>
              )}
              <button
                onClick={() => void take(arriving.length)}
                disabled={busy}
                className="rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy
                  ? "Writing…"
                  : `Take ${arriving.length} change${arriving.length === 1 ? "" : "s"}`}
              </button>
            </>
          ) : (
            <p className="text-slate-600">
              Nothing on World Anvil that the file does not already hold.
            </p>
          )}

          {incoming.title && incoming.title.trim() !== title.trim() && (
            <p className="mt-2 text-[11px] text-amber-800">
              Titled &ldquo;{incoming.title}&rdquo; on World Anvil and &ldquo;{title}&rdquo; here.
              The page of things left to write lists the titles that differ and lets you
              choose between them.
            </p>
          )}

          {(incoming.blank?.length ?? 0) > 0 && (
            <p className="mt-2 text-[11px] text-slate-500">
              Empty on World Anvil while the file has text, so left alone:{" "}
              {incoming.blank!.map((b) => b.label).join(", ")}. Clear those here
              if the site is right.
            </p>
          )}
          {(incoming.composed?.length ?? 0) > 0 && (
            <p className="mt-1 text-[11px] text-slate-500">
              Written from Vital Statistics rows rather than read back:{" "}
              {incoming.composed!.map((c) => c.label).join(", ")}.
            </p>
          )}
          {(incoming.unpulled?.length ?? 0) > 0 && (
            <div className="mt-1 text-[11px] text-amber-800">
              Linked on World Anvil, but the titles would not find the same
              articles again, so left out:
              <ul className="ml-4 list-disc">
                {incoming.unpulled!.map((u) => (
                  <li key={u.key}>
                    {u.label}: {u.problem}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {tookIn && (
        <p className="mt-2 text-xs text-emerald-800">
          {tookIn.pulled && tookIn.pulled.length > 0
            ? `Took ${tookIn.pulled.length} field${tookIn.pulled.length === 1 ? "" : "s"} from World Anvil.`
            : "Nothing needed taking."}
          {tookIn.failed && tookIn.failed.length > 0 && (
            <span className="text-red-700">
              {" "}
              {tookIn.failed.length} did not land: {tookIn.failed.join(", ")}
            </span>
          )}
          {tookIn.kept && (
            <span className="text-slate-500"> The file as it was is at {tookIn.kept}.</span>
          )}
          {tookIn.commit?.committed ? (
            <span className="text-slate-500"> Committed as {tookIn.commit.sha}.</span>
          ) : tookIn.commit && tookIn.commit.reason !== "nothing to commit" ? (
            <span className="text-amber-700"> Not committed: {tookIn.commit.reason}</span>
          ) : null}
        </p>
      )}

      {plan?.tracked && !plan.conflict && (
        <div className="mt-2 text-xs">
          {pending > 0 ? (
            <>
              <p className="mb-1 text-slate-700">
                {plan.changed!.length > 0
                  ? `${plan.changed!.length} field${plan.changed!.length === 1 ? "" : "s"} differ, ${plan.unchanged} match`
                  : `Every field matches the live article`}
                {movingLinks > 0 &&
                  `${plan.changed!.length > 0 ? ", and " : ", but "}${movingLinks} sidebar link${
                    movingLinks === 1 ? "" : "s"
                  } would change`}
                {movingPanel > 0 &&
                  `${plan.changed!.length > 0 || movingLinks > 0 ? ", and " : ", but "}the sidebar panel would be rewritten`}
                {metadata.length > 0 &&
                  `${plan.changed!.length > 0 || movingLinks > 0 || movingPanel > 0 ? ", and " : ", but "}${metadata
                    .map((m) => m.label)
                    .join(" and ")} would change`}
                {plan.changed!.length > 0 ? ":" : "."}
              </p>
              <ul className="mb-2 space-y-0.5 font-mono text-[11px] text-slate-600">
                {plan.changed!.map((c) => (
                  <li key={c.key}>
                    {c.key} · live {c.remote} → local {c.local} chars
                  </li>
                ))}
                {metadata.map((m) => (
                  <li key={m.key}>
                    {m.label} · {m.live || "none"} → {m.local || "none"}
                  </li>
                ))}
              </ul>
              <button
                onClick={() => void send()}
                disabled={busy}
                className="rounded bg-amber-700 px-3 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Pushing…" : `Push ${pending} change${pending === 1 ? "" : "s"}`}
              </button>
            </>
          ) : (
            <p className="text-slate-600">
              Every field matches the live article. Nothing to push.
            </p>
          )}
        </div>
      )}

      {/* A property the file names and World Anvil cannot take — a category
          that is not there any more, or was mistyped. It used to be dropped
          without a word, so the check reported nothing pending at all. */}
      {plan?.tracked && refused.length > 0 && (
        <div className="mt-2 space-y-1">
          {refused.map((m) => (
            <p
              key={m.key}
              className="rounded border border-red-300 bg-red-50 p-2 text-[11px] text-red-900"
            >
              <strong>{m.label}</strong> — not sent: {m.problem} The file says{" "}
              <span className="font-mono">{m.local}</span>; the article is filed
              under <span className="font-mono">{m.live || "nothing"}</span>.
              {(m.newCategories?.length ?? 0) > 0 && (
                <button
                  onClick={() => void makeCategory(m.local, m.newCategories!)}
                  disabled={busy}
                  className="ml-2 rounded bg-slate-800 px-1.5 py-px font-medium text-white disabled:opacity-50"
                >
                  Make it on World Anvil
                </button>
              )}
            </p>
          ))}
        </div>
      )}

      {plan?.tracked && (plan.sidebarLinks?.length ?? 0) > 0 && (
        <div className="mt-2 space-y-1">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Sidebar rows linking to another article
          </p>
          {plan.sidebarLinks!.map((row) => (
            <div key={row.label} className="flex items-baseline gap-2 text-[11px]">
              <span className="w-40 shrink-0 truncate text-slate-500">{row.label}</span>
              <span className="font-medium text-slate-700">{row.value}</span>
              {row.clear ? (
                row.differs ? (
                  <span className="text-amber-700">→ cleared, removing {row.live}</span>
                ) : (
                  <span className="text-slate-400">· left empty, and empty on the site</span>
                )
              ) : row.target || row.targets ? (
                row.differs ? (
                  <span className="text-amber-700">
                    → links to{" "}
                    {row.targets
                      ? row.targets.map((t) => t.title).join(", ")
                      : row.target!.title}
                    {row.live ? `, replacing ${row.live}` : ", currently empty"}
                  </span>
                ) : (
                  <span className="text-slate-400">
                    · already linked
                    {row.targets && row.targets.length > 1
                      ? ` (${row.targets.length} articles)`
                      : ""}
                  </span>
                )
              ) : (
                <span className="text-slate-500">· {row.problem}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {plan?.tracked && (plan.sidebarWarnings?.length ?? 0) > 0 && (
        <div className="mt-2 space-y-1">
          {plan.sidebarWarnings!.map((w) => (
            <p
              key={w.label}
              className={`rounded border p-2 text-[11px] ${
                w.severity === "refuse"
                  ? "border-red-300 bg-red-50 text-red-900"
                  : "border-amber-300 bg-amber-50 text-amber-900"
              }`}
            >
              <strong>{w.label}</strong>
              {w.severity === "refuse" && " — not sent"}: {w.note}
            </p>
          ))}
        </div>
      )}

      {plan?.tracked && plan.sidebarPanel && (
        <div className="mt-2 text-[11px]">
          <p className="font-semibold uppercase tracking-wide text-slate-500">
            Sidebar panel · {plan.sidebarPanel.rows.join(", ")}
          </p>
          <p className="mt-0.5 text-slate-500">
            These rows name no World Anvil field, so they are written into the
            open-ended block instead.
          </p>
          <pre className="mt-1 overflow-x-auto whitespace-pre-wrap rounded border border-slate-200 bg-white p-2 font-mono text-[10px] text-slate-700">
            {plan.sidebarPanel.text}
          </pre>
          {!plan.sidebarPanel.safe ? (
            <p className="mt-1 rounded border border-red-300 bg-red-50 p-2 text-red-900">
              <strong>Not sent.</strong> The block on World Anvil holds
              something this tool did not write, so overwriting it would throw
              that away. Live: <span className="font-mono">{plan.sidebarPanel.live}</span>
            </p>
          ) : plan.sidebarPanel.differs && plan.sidebarPanel.live ? (
            <p className="mt-1 rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
              Replaces what is there now:{" "}
              <span className="font-mono">{plan.sidebarPanel.live}</span>
            </p>
          ) : plan.sidebarPanel.differs ? (
            <p className="mt-1 text-slate-400">The block is empty on World Anvil.</p>
          ) : (
            <p className="mt-1 text-slate-400">· already matches the site</p>
          )}
        </div>
      )}

      {plan?.tracked && (plan.sidebarUnknown?.length ?? 0) > 0 && (
        <p className="mt-2 text-[11px] text-slate-500">
          Sidebar rows naming no World Anvil field:{" "}
          {plan.sidebarUnknown!.join(", ")}
        </p>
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
          {done.forced && (
            <span className="text-amber-700">
              {" "}
              Overwrote the live article; it is saved at {done.keptCopy}.
            </span>
          )}
          {done.commit?.committed ? (
            <span className="text-slate-500">
              {" "}
              Committed as {done.commit.sha}.
            </span>
          ) : done.commit && done.commit.reason !== "nothing to commit" ? (
            <span className="text-amber-700"> Not committed: {done.commit.reason}</span>
          ) : null}
          <HomepageNote result={done.homepage} />
        </p>
      )}
    </section>
  );
}

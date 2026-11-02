import { useEffect, useEffectEvent, useRef, useState } from "react";
import type {
  BulkEntry, BulkPlan, BulkPullPlan, BulkPullResult, BulkResult, CreatedAll,
  HistoriesSent, JobKind, PendingHistory, PublishJob, Uncreated,
} from "./api";
import {
  categoriesToMake, confirmCategories, ensureCategory, publishJob, readable,
  startJob, stopJob,
} from "./api";
import { forget, remember, stored } from "./prefs";
import { HomepageNote } from "./HomepageList";
import { homepageWords } from "./homepageWords";
import PendingParentLinks from "./PendingParentLinks";
import CoverSettings from "./CoverSettings";
import Timelines from "./Timelines";

/**
 * What a check found, kept so that opening an article does not throw it away.
 *
 * `prefs` is for view settings — which rows are shown, which headings are
 * folded — and a check result is not one of those. It is here anyway because
 * of what it costs: a hundred and fifty requests and several minutes, lost to
 * a click on an article in the list beside it.
 *
 * What makes that safe is that it carries the moment it was taken. A folded
 * heading is true until somebody unfolds it; a check is true until somebody
 * edits an article, here or on the site. So it comes back saying how old it
 * is, and thrown away with one press.
 */
const KEPT = "publishCheck";

type Kept = {
  /** When the check finished, ISO. Empty means nothing was ever kept. */
  at: string;
  plan: BulkPlan | null;
  chosen: string[];
  uncreated: Uncreated[];
  making: string[];
  back: BulkPullPlan | null;
  bringing: string[];
  result: BulkResult | null;
  brought: BulkPullResult | null;
  /** The last job whose answer was taken in, so a job that finished while the
   *  page was closed is taken in once on return, and only once. */
  adopted: string;
};

const NOTHING: Kept = {
  at: "", plan: null, chosen: [], uncreated: [], making: [], back: null,
  bringing: [], result: null, brought: null, adopted: "",
};

/** How long ago, in the words somebody would use out loud. */
function since(at: string): string {
  const ms = Date.now() - new Date(at).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "a moment ago";
  const minutes = Math.round(ms / 60000);
  if (minutes < 1) return "just now";
  if (minutes === 1) return "a minute ago";
  if (minutes < 60) return `${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  if (hours === 1) return "an hour ago";
  if (hours < 24) return `${hours} hours ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

type Busy = "" | "checking" | "pushing" | "creating" | "reading" | "pulling" | "linking" | "covering";

const BUSY: Record<JobKind, Busy> = {
  check: "checking", look: "reading", pull: "pulling", push: "pushing",
  create: "creating", parents: "linking", covers: "covering",
  sync: "reading", settle: "pushing", histories: "pushing",
};

/** What the progress line says a job is doing, counted and in hand. */
const COUNTING: Record<JobKind, {
  done: string; doing: string; note: string;
  /** What is being counted, where it is not articles. */
  unit?: string; units?: string;
}> = {
  check: {
    done: "Read", doing: "reading",
    note: "One request per article, a moment apiece. What has been read so far is listed below as it arrives.",
  },
  look: {
    done: "Read", doing: "reading",
    note: "Asking World Anvil what it holds for each article that moved there. Nothing is written.",
  },
  pull: {
    done: "Wrote", doing: "pulling",
    note: "Each file is copied aside first, written, and committed. What has landed so far is listed below.",
  },
  push: {
    done: "Pushed", doing: "sending",
    note: "Each one is read, written, read back and committed. What has gone so far is listed below as it lands.",
  },
  create: {
    done: "Created", doing: "creating",
    note: "Each arrives on World Anvil as its file says: private and a Draft unless chosen otherwise.",
  },
  parents: {
    done: "Linked", doing: "linking",
    note: "Each child is read first; a parent already set to somebody else is left alone and listed.",
  },
  covers: {
    done: "Covered", doing: "covering",
    note: "Each article is read first; one with a cover of its own is left alone and listed.",
  },
  // Started from the Sync page, which shows what they find.
  sync: {
    done: "Read", doing: "comparing",
    note: "A comparison of every article started from the Sync page. Its findings are shown there.",
  },
  settle: {
    done: "Settled", doing: "settling",
    note: "Differences picked on the Sync page, being applied. Its results are shown there.",
  },
  histories: {
    done: "Sent", doing: "sending", unit: "timeline entry", units: "timeline entries",
    note: "Each live entry is updated and read back; each new one is created, public.",
  },
};

/**
 * Whether a push has anything to do for an entry: something to send, or a file
 * holding work git has not recorded. The second is a change already on World
 * Anvil — a category moved from the article's own page — which a push records
 * and commits without sending anything. Leaving it out left the file changed
 * for good with nothing on this page ever offering it.
 */
function publishable(e: BulkEntry): boolean {
  return e.pending > 0 || (Boolean(e.uncommitted) && !e.conflict);
}

/** How often a running job is asked where it has got to. */
const EVERY = 800;

/**
 * Publishing several entities at once. Checking and sending stay two separate
 * presses, as they are for a single article: nothing leaves the machine until
 * a plan has been read and the entities to send have been chosen.
 *
 * The long work — the check, the push, the pull — runs on the backend as a
 * job, and this page watches it. Leaving the page leaves the job running;
 * coming back picks it up where it has got to, or takes in what it found if it
 * finished in the meantime.
 */
export default function PublishAll({
  onClose,
  onPushed,
  every = EVERY,
}: {
  onClose: () => void;
  onPushed: () => void;
  /** How often to ask, in milliseconds. Shorter in the tests. */
  every?: number;
}) {
  // Read once, at mount, from whatever the last check left behind.
  // Merged over the empty one, so a check kept by an older version of this
  // page, before it kept pushes and pulls too, reads as having none of them.
  const [was] = useState<Kept>(() => ({ ...NOTHING, ...stored<Kept>(KEPT, NOTHING) }));
  const [plan, setPlan] = useState<BulkPlan | null>(was.plan);
  const [chosen, setChosen] = useState<Set<string>>(new Set(was.chosen));
  // Timeline entries unticked in the check. Everything found is sent unless
  // taken out, as `book:key`.
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  // When the kept check was taken, so the page can say rather than imply.
  const [taken, setTaken] = useState(was.at);
  const [result, setResult] = useState<BulkResult | null>(was.result);
  // The other direction. A check works out what each file would send, so an
  // article somebody edited on the site reads as a conflict and nothing more.
  // Asking what it holds is a second pass, in the opposite direction.
  const [back, setBack] = useState<BulkPullPlan | null>(was.back);
  const [bringing, setBringing] = useState<Set<string>>(new Set(was.bringing));
  const [brought, setBrought] = useState<BulkPullResult | null>(was.brought);
  // Entities with no article on World Anvil at all. A push has nothing to send
  // for one, so they were left out of this page entirely and a new article
  // could sit unpublished while the page that publishes everything said
  // nothing about it. Creating stays its own act, and its own button.
  const [uncreated, setUncreated] = useState<Uncreated[]>(was.uncreated);
  const [making, setMaking] = useState<Set<string>>(new Set(was.making));
  const [makingCategories, setMakingCategories] = useState(false);
  const [adopted, setAdopted] = useState(was.adopted);
  // The job this page is watching, as last reported.
  const [job, setJob] = useState<PublishJob | null>(null);
  // How the last job ended, when that is worth a line: stopped part way.
  const [note, setNote] = useState("");
  const [everything, setEverything] = useState(false);
  // Read every article from the site, even one the world listing shows is
  // unchanged since it was last read.
  const [fresh, setFresh] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Which articles have already been offered with a box, so one arriving
  // mid-check is ticked as it lands and a box somebody has since unticked is
  // left alone.
  const offered = useRef(new Set<string>());

  // What Send all still has to start once the job in hand finishes: the new
  // articles after the pushes, then the timeline entries. Creating after
  // pushing, so a new article's links to ones just updated land on articles
  // that already say what they now say; the entries last, so their links can
  // name the articles just made.
  const then = useRef<{ kind: JobKind; options: Parameters<typeof startJob>[1] }[]>([]);

  // The next of those, unless the run was stopped, which stops the rest too.
  function carryOn(stopped: boolean) {
    const next = then.current.shift();
    if (stopped) then.current = [];
    else if (next) void begin(next.kind, next.options ?? {});
  }

  // The jobs this page started, and whether it is starting one now. A poll
  // still in flight for the push can come back with the create the page has
  // just started in its place, already finished; that is not a restart, and
  // the watch on the new job reports it.
  const mine = useRef(new Set<string>());
  const starting = useRef(false);

  const running = Boolean(job?.running);
  const busy: Busy = running && job?.kind ? BUSY[job.kind] : "";

  useEffect(() => {
    // A job's partial answer is not kept: after a restart it would come back
    // looking like a finished check.
    if (running) return;
    if (!taken && !plan && !back && !result && !brought && !adopted) return;
    remember<Kept>(KEPT, {
      at: taken, plan, chosen: [...chosen], uncreated, making: [...making],
      back, bringing: [...bringing], result, brought, adopted,
    });
  }, [running, taken, plan, chosen, uncreated, making, back, bringing, result,
      brought, adopted]);

  /** What a job has found so far, put where the page shows it. */
  function show(j: PublishJob) {
    if (!j.result) return;
    const fresh = (slugs: string[]) => {
      const now = slugs.filter((slug) => !offered.current.has(slug));
      now.forEach((slug) => offered.current.add(slug));
      return now;
    };
    if (j.kind === "check") {
      const found = j.result as BulkPlan;
      setPlan(found);
      setUncreated(found.uncreated);
      const ticked = fresh(found.entries.filter(publishable).map((e) => e.slug));
      if (ticked.length) setChosen((was) => new Set([...was, ...ticked]));
    } else if (j.kind === "look") {
      const found = j.result as BulkPullPlan;
      setBack(found);
      // Only the ones with something to bring back are ticked.
      const ticked = fresh(found.entries
        .filter((e) => e.sections.length || e.rows.length || e.metadata.length)
        .map((e) => e.slug));
      if (ticked.length) setBringing((was) => new Set([...was, ...ticked]));
    } else if (j.kind === "pull") {
      setBrought(j.result as BulkPullResult);
    } else if (j.kind === "push") {
      setResult(j.result as BulkResult);
    }
  }

  /** A finished job, taken in once. */
  function adopt(j: PublishJob) {
    setAdopted(j.id);
    setJob(j);
    if (j.error) setError(j.error);
    setNote(j.stopped ? `Stopped after ${j.done} of ${j.total}.` : "");
    if (!j.result) return;
    show(j);
    if (j.kind === "check") {
      const found = j.result as BulkPlan;
      setMaking(new Set(found.uncreated.map((u) => u.slug)));
      setTaken(j.finishedAt || new Date().toISOString());
      // A run that ended short of the list without being asked to stopped
      // because World Anvil went quiet, and the last article it could not
      // read says why.
      if (!j.stopped && found.considered < j.total && found.unreadable.length) {
        setError(found.unreadable[found.unreadable.length - 1].reason);
      }
      // Files moved to follow the site, so the list beside this page is
      // filed under paths that are gone.
      if (found.categories?.refiled || found.states?.updated.length) onPushed();
    } else if (j.kind === "look") {
      const found = j.result as BulkPullPlan;
      if (!j.stopped && found.considered < j.total && found.unreadable.length) {
        setError(found.unreadable[found.unreadable.length - 1].reason);
      }
    } else if (j.kind === "pull") {
      const found = j.result as BulkPullResult;
      if (!found.pulled.length && found.failed.length) setError(found.failed[0].reason);
      // What landed in full, and what turned out to match already, is done
      // with. Left in place, its box and its ticks went on offering a write
      // that had happened, and the check above still called it a conflict.
      // A partial or failed pull stays, so it can be tried again.
      const done = new Set([
        ...found.pulled.filter((p) => p.failed.length === 0).map((p) => p.slug),
        ...found.quiet.map((q) => q.slug),
      ]);
      const left = (slugs: Set<string>) => new Set([...slugs].filter((s) => !done.has(s)));
      setBack((was) => {
        if (!was) return was;
        const entries = was.entries.filter((e) => !done.has(e.slug));
        const coming = entries.filter(
          (e) => e.sections.length || e.rows.length || e.metadata.length).length;
        return coming || was.unreadable.length ? { ...was, entries, coming } : null;
      });
      setBringing(left);
      setPlan((was) => was && { ...was, entries: was.entries.filter((e) => !done.has(e.slug)) });
      setChosen(left);
      onPushed();
    } else if (j.kind === "push") {
      const found = j.result as BulkResult;
      if (!found.pushed.length && found.failed.length) setError(found.failed[0].reason);
      // What the check said would be sent has been sent, or refused with a
      // reason below. Either way it no longer describes the site.
      setPlan(null);
      setTaken("");
      onPushed();
      carryOn(Boolean(j.stopped));
    } else if (j.kind === "histories") {
      const done = j.result as HistoriesSent;
      const gone = new Set(done.sent.map((s) => `${s.book}:${s.key}`));
      if (done.failed.length) {
        setError(done.failed.map((f) => `${f.heading}: ${f.reason}`).join("; "));
      }
      setNote(`Sent ${done.sent.length} timeline entr${done.sent.length === 1 ? "y" : "ies"}.`);
      setPlan((was) => was?.histories ? {
        ...was,
        histories: {
          ...was.histories,
          entries: was.histories.entries.filter((e) => !gone.has(`${e.book}:${e.key}`)),
        },
      } : was);
    } else if (j.kind === "create") {
      const done = j.result as CreatedAll;
      if (done.failed.length > 0) setError(done.failed[0].reason);
      else if (done.homepage?.error) setError(homepageWords(done.homepage));
      setUncreated((was) =>
        was.filter((u) => !done.created.some((c) => c.slug === u.slug)));
      setMaking(new Set());
      onPushed();
      carryOn(Boolean(j.stopped));
    }
  }

  // On arrival: a job may be running that this page started before it was
  // left, or may have finished since.
  const arrived = useEffectEvent((j: PublishJob) => {
    if (!j.id) return;
    if (j.running) {
      setJob(j);
      show(j);
    } else if (j.id !== was.adopted) {
      adopt(j);
    }
  });
  useEffect(() => {
    let wanted = true;
    publishJob()
      .then((j) => wanted && arrived(j))
      .catch(() => {});
    return () => {
      wanted = false;
    };
  }, []);

  // Watching. The page asks rather than being told, the way the picture
  // reading is watched.
  const watching = job?.running ? job.id : "";
  const heard = useEffectEvent((j: PublishJob, watched: string) => {
    if (j.id !== watched) {
      if (j.running) {
        // Started from somewhere else — another tab. Watch that one.
        setJob(j);
        show(j);
        return;
      }
      if (starting.current || mine.current.has(j.id)) return;
      setJob(null);
      setError(
        "The backend was restarted while this was running. What it " +
        "finished is on disk and committed; the rest did not happen.");
      return;
    }
    if (j.running) {
      setJob(j);
      show(j);
    } else {
      adopt(j);
    }
  });
  useEffect(() => {
    if (!watching) return;
    let wanted = true;
    const timer = window.setInterval(() => {
      publishJob()
        .then((j) => wanted && heard(j, watching))
        .catch(() => {});
    }, every);
    return () => {
      wanted = false;
      window.clearInterval(timer);
    };
  }, [watching, every]);

  async function begin(kind: JobKind,
                       options: { slugs?: string[]; onlyChanged?: boolean; fresh?: boolean;
                                  entries?: { book: string; key: string }[] }) {
    setError(null);
    setNote("");
    starting.current = true;
    try {
      const j = await startJob(kind, options);
      mine.current.add(j.id);
      setJob(j);
    } catch (e) {
      setError(readable(e));
    } finally {
      starting.current = false;
    }
  }

  async function stop() {
    try {
      setJob(await stopJob());
    } catch (e) {
      setError(readable(e));
    }
  }

  function discard() {
    forget(KEPT);
    setPlan(null);
    setChosen(new Set());
    setBack(null);
    setBringing(new Set());
    setUncreated([]);
    setMaking(new Set());
    setTaken("");
    setResult(null);
    setBrought(null);
    setNote("");
  }

  /** Make the categories the checked files name and World Anvil lacks, once
   *  the author says the paths are meant, then check again so each article's
   *  category is offered as an ordinary pending change. */
  async function makeCategories(entries: BulkEntry[]) {
    const levels = entries.flatMap((e) => e.newCategories ?? []);
    if (!confirmCategories(levels)) return;
    setMakingCategories(true);
    setError(null);
    try {
      // Each distinct deepest path once; its parents come with it.
      const paths = [...new Set(levels)].filter(
        (p) => !levels.some((q) => q.startsWith(p + " / ")));
      for (const path of paths) await ensureCategory(path);
    } catch (e) {
      setError(readable(e));
      return;
    } finally {
      setMakingCategories(false);
    }
    await check();
  }

  async function check() {
    // The kept check goes as the new one starts, so that coming back to the
    // page mid-check does not flash the old one first.
    forget(KEPT);
    offered.current = new Set();
    setChosen(new Set());
    setSkipped(new Set());
    setResult(null);
    setPlan(null);
    setBack(null);
    setBringing(new Set());
    setBrought(null);
    setTaken("");
    await begin("check", everything && fresh
      ? { onlyChanged: false, fresh: true }
      : { onlyChanged: !everything });
  }

  /** Ask what World Anvil holds for the articles that have moved there.
   *  Reads only. */
  async function lookBack(slugs: string[]) {
    offered.current = new Set();
    setBringing(new Set());
    setBrought(null);
    setBack(null);
    await begin("look", { slugs });
  }

  /** Write what the site holds into each chosen file. Sends nothing. */
  async function bringBack() {
    const slugs = [...bringing];
    if (!window.confirm(
      `Pull ${slugs.length} article${slugs.length === 1 ? "" : "s"} over the ` +
      "local copy? The file is kept first and nothing local is emptied.",
    )) {
      return;
    }
    setBrought(null);
    await begin("pull", { slugs });
  }

  async function send() {
    const slugs = [...chosen];
    if (
      !window.confirm(
        `Push ${slugs.length} article${slugs.length === 1 ? "" : "s"} to World Anvil?`,
      )
    ) {
      return;
    }
    setResult(null);
    await begin("push", { slugs });
  }

  /** Create and update the ticked timeline entries, on both timelines. */
  async function sendTimelines(entries: PendingHistory[]) {
    const fresh = entries.filter((e) => e.kind === "new").length;
    const plural = (n: number) => (n === 1 ? "y" : "ies");
    if (!window.confirm(
      `Send ${entries.length} timeline entr${plural(entries.length)} to World Anvil?` +
        (fresh ? `\n\n${fresh} of them are new, and are created public.` : ""),
    )) {
      return;
    }
    await begin("histories", { entries: entries.map(({ book, key }) => ({ book, key })) });
  }

  async function make() {
    const slugs = [...making];
    if (
      !window.confirm(
        `Create ${slugs.length} article${slugs.length === 1 ? "" : "s"} on World Anvil?

` +
          "Each arrives as its file says: private and a Draft unless another " +
          "was chosen when it was made. Its category, icon and linked rows are " +
          "sent straight after." +
          categoriesToMake(uncreated
            .filter((u) => making.has(u.slug))
            .flatMap((u) => u.newCategories ?? [])),
      )
    ) {
      return;
    }
    await begin("create", { slugs });
  }

  /** Push the ticked updates, create the ticked new articles and send the
   *  ticked timeline entries, one after the other, on one confirmation. Doing
   *  them separately meant checking again in between, since a push puts the
   *  check away, and the timeline entries with it. */
  async function sendAll() {
    const pushing = [...chosen];
    const creating = [...making];
    const entries = timelineTicked.map(({ book, key }) => ({ book, key }));
    const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
    const parts = [
      pushing.length ? `push ${pushing.length} article${plural(pushing.length, "", "s")}` : "",
      creating.length
        ? `create ${creating.length} new one${plural(creating.length, "", "s")}` : "",
      entries.length
        ? `send ${entries.length} timeline entr${plural(entries.length, "y", "ies")}` : "",
    ].filter(Boolean);
    const said = parts.join(", ").replace(/, ([^,]*)$/, " and $1");
    const fresh = timelineTicked.filter((e) => e.kind === "new").length;
    if (
      !window.confirm(
        `${said.charAt(0).toUpperCase()}${said.slice(1)} on World Anvil?\n\n` +
          "The pushes go first, then the new articles, each arriving as its " +
          "file says, then the timeline entries." +
          (fresh ? ` ${fresh} of the entries are new, and are created public.` : "") +
          categoriesToMake(uncreated
            .filter((u) => making.has(u.slug))
            .flatMap((u) => u.newCategories ?? [])),
      )
    ) {
      return;
    }
    const steps: { kind: JobKind; options: Parameters<typeof startJob>[1] }[] = [];
    if (pushing.length) steps.push({ kind: "push", options: { slugs: pushing } });
    if (creating.length) steps.push({ kind: "create", options: { slugs: creating } });
    if (entries.length) steps.push({ kind: "histories", options: { entries } });
    const [first, ...rest] = steps;
    if (!first) return;
    then.current = rest;
    if (first.kind === "push") setResult(null);
    await begin(first.kind, first.options ?? {});
  }

  function toggle(slug: string) {
    setChosen((was) => {
      const next = new Set(was);
      if (next.has(slug)) next.delete(slug);
      else next.add(slug);
      return next;
    });
  }

  // The timeline entries the check found and nobody has unticked.
  const timelineTicked = (plan?.histories?.entries ?? [])
    .filter((e) => !skipped.has(`${e.book}:${e.key}`));
  // Send all is offered when there are two or more kinds of thing to send.
  const kinds = [chosen.size, making.size, timelineTicked.length].filter((n) => n > 0).length;

  const sendable = plan?.entries.filter(publishable) ?? [];
  // A conflict has nothing to send only because sending it was stopped, and
  // it is listed above as changed on World Anvil. Calling it matching too
  // said both at once.
  const quiet = plan?.entries.filter((e) => !publishable(e) && !e.conflict) ?? [];

  function summary(e: BulkEntry) {
    const parts: string[] = [];
    if (e.fields.length) parts.push(`${e.fields.length} field${e.fields.length === 1 ? "" : "s"}`);
    if (e.links.length) parts.push(`${e.links.length === 1 ? "link" : "links"}: ${e.links.join(", ")}`);
    if (e.panel) parts.push("the sidebar panel");
    if (e.properties?.length) parts.push(e.properties.join(" and "));
    if (e.refused?.length) parts.push(`${e.refused.length} refused`);
    if (parts.length === 0 && e.uncommitted) {
      return "already on World Anvil; pushing commits the file and sends nothing";
    }
    return parts.join(", ");
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Publish</h1>
        <label className="flex items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={everything}
            onChange={(e) => setEverything(e.target.checked)}
          />
          check every tracked article, not only the ones whose text changed
        </label>
        {everything && (
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={fresh}
              onChange={(e) => setFresh(e.target.checked)}
            />
            read each one from World Anvil, even if unchanged there
          </label>
        )}
        <div className="ml-auto flex items-center gap-3">
          <button
            onClick={check}
            disabled={busy !== ""}
            className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
          >
            {busy === "checking" ? "Checking…" : "Check"}
          </button>
          <button onClick={onClose} className="text-xs text-slate-500 underline">
            back to the editor
          </button>
        </div>
      </header>

      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        Checking reads each article from World Anvil. By default only the
        articles whose publishable text differs from the manifest, or whose file
        holds work not yet committed, are read; a link or a composed panel can
        differ without either, which is what checking everything is for. A
        check of everything lists the world first, and an article whose date
        there matches the copy last read answers from that copy.
      </p>

      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto px-6 py-3">
        {job?.running && job.kind && (() => {
          const words = COUNTING[job.kind];
          return (
            <div className="mb-3 rounded border border-slate-200 bg-slate-50 p-2">
              <div className="flex items-baseline gap-3">
                <p className="text-sm text-slate-600">
                  {job.total === 0
                    ? job.now
                      ? `Reading ${job.now} again…`
                      : "Working out which articles to read…"
                    : `${words.done} ${job.done} of ${job.total} ${
                        job.total === 1 ? words.unit ?? "article" : words.units ?? "articles"
                      }${
                        job.stopping
                          ? " · stopping after this one"
                          : job.now ? ` · ${words.doing} ${job.now}` : ""
                      }`}
                </p>
                <button
                  onClick={() => void stop()}
                  disabled={job.stopping}
                  className="ml-auto rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
                >
                  {job.stopping ? "stopping…" : "stop"}
                </button>
              </div>
              {job.total > 0 && (
                <div className="mt-1.5 h-1 w-full overflow-hidden rounded bg-slate-200">
                  <div
                    className="h-full bg-amber-600 transition-all duration-200"
                    style={{ width: `${(job.done / job.total) * 100}%` }}
                  />
                </div>
              )}
              <p className="mt-1 text-[11px] text-slate-400">
                {words.note} This runs on the backend: other pages can be
                opened while it goes, and it will be here on return.
              </p>
            </div>
          );
        })()}

        {kinds >= 2 && plan && (
          <div className="mb-3 flex items-center gap-3 rounded border border-slate-300 bg-white p-2">
            <button
              onClick={() => void sendAll()}
              disabled={busy !== ""}
              className="rounded bg-emerald-800 px-3 py-1 text-sm font-medium text-white disabled:bg-slate-300"
            >
              {"Send all: " + [
                chosen.size ? `push ${chosen.size}` : "",
                making.size ? `create ${making.size}` : "",
                timelineTicked.length ? `timeline ${timelineTicked.length}` : "",
              ].filter(Boolean).join(", ")}
            </button>
            <span className="text-[11px] text-slate-500">
              the ticked updates below, then the ticked new articles, then the
              ticked timeline entries, without checking again in between
            </span>
          </div>
        )}

        {note && !running && (
          <p className="mb-3 text-xs text-slate-600">{note}</p>
        )}

        {plan && (
          <>
            <p className="mb-3 text-xs text-slate-600">
              {plan.considered} of {plan.tracked} tracked articles read
              {plan.fetched !== undefined && plan.fetched < plan.considered &&
                ` · ${plan.fetched} from the site, the rest unchanged there since last read`}
              {plan.scope === "changed" &&
                ` · ${plan.changedLocally} differ from the manifest`}
              {sendable.length === 0 && busy !== "checking" &&
                (plan.considered < (plan.scope === "everything"
                  ? plan.tracked
                  : plan.scope === "changed" ? plan.changedLocally : 0)
                  // Stopped part way: the rest were never read, so "nothing
                  // to send" would claim more than the check knows.
                  ? " · nothing to send among these"
                  : " · nothing to send")}
            </p>

            {/* A check kept from an earlier visit. It is worth keeping — a
                full one is a hundred and fifty requests — and it is worth
                saying how old it is, because an article edited since is not
                in it and nothing about the list above would show that. */}
            {taken && busy === "" && (
              <p className="mb-3 flex items-baseline gap-2 text-[11px] text-slate-500">
                <span>
                  Read {since(taken)}. Anything edited since, here or on World
                  Anvil, is not in this.
                </span>
                <button onClick={discard} className="underline">
                  throw it away
                </button>
              </p>
            )}

            {sendable.length > 0 && (
              <>
                <div className="mb-2 flex items-center gap-3">
                  <button
                    onClick={send}
                    disabled={busy !== "" || chosen.size === 0}
                    className="rounded bg-amber-700 px-3 py-1 text-sm font-medium text-white disabled:bg-slate-300"
                  >
                    {busy === "pushing"
                      ? "Pushing…"
                      : `Push ${chosen.size} article${chosen.size === 1 ? "" : "s"}`}
                  </button>
                  <button
                    onClick={() => setChosen(new Set(sendable.map((e) => e.slug)))}
                    className="text-xs text-slate-500 underline"
                  >
                    all
                  </button>
                  <button
                    onClick={() => setChosen(new Set())}
                    className="text-xs text-slate-500 underline"
                  >
                    none
                  </button>
                </div>

                {sendable.map((e) => (
                  <label
                    key={e.slug}
                    className="flex items-baseline gap-3 border-b border-slate-100 py-1.5 text-xs"
                  >
                    <input
                      type="checkbox"
                      checked={chosen.has(e.slug)}
                      onChange={() => toggle(e.slug)}
                    />
                    <span className="w-52 shrink-0 truncate font-medium">{e.title}</span>
                    <span className="text-slate-600">{summary(e)}</span>
                    {e.blocked.length > 0 && (
                      <span className="ml-auto text-[11px] text-slate-400">
                        {e.blocked.length} row
                        {e.blocked.length === 1 ? "" : "s"} still unresolved
                      </span>
                    )}
                  </label>
                ))}
              </>
            )}

            {plan.entries.some((e) => e.newCategories?.length) && (
              <div className="mt-3 rounded border border-red-300 bg-red-50 p-2 text-[11px] text-red-900">
                <strong>Filed under a category World Anvil does not have:</strong>{" "}
                {plan.entries.filter((e) => e.newCategories?.length)
                  .map((e) => e.title).join(", ")}. Their category is not sent
                until it exists.
                <button
                  onClick={() => void makeCategories(
                    plan.entries.filter((e) => e.newCategories?.length))}
                  disabled={busy !== "" || makingCategories}
                  className="ml-2 rounded bg-slate-800 px-1.5 py-px font-medium text-white disabled:opacity-50"
                >
                  {makingCategories ? "Making…" : "Make them on World Anvil"}
                </button>
              </div>
            )}

            {plan.entries.some((e) => e.conflict) && (
              <div className="mt-3 rounded border border-amber-300 bg-amber-50 p-2 text-[11px] text-amber-900">
                <strong>Changed on World Anvil since last read, so not sent:</strong>{" "}
                {plan.entries.filter((e) => e.conflict).map((e) => e.title).join(", ")}.
                <div className="mt-1.5">
                  {/* A check works out what each file would send, so all it can
                      say here is that the site has moved. What it moved to is
                      only knowable by asking the other way round. */}
                  <button
                    onClick={() =>
                      void lookBack(
                        plan.entries.filter((e) => e.conflict).map((e) => e.slug),
                      )
                    }
                    disabled={busy !== ""}
                    className="rounded bg-amber-800 px-2 py-0.5 font-medium text-white disabled:bg-slate-300"
                  >
                    {busy === "reading" ? "Reading…" : "See what's different"}
                  </button>
                </div>
              </div>
            )}

            {back && (() => {
              // Most of these usually have nothing coming. Opening an article
              // in the World Anvil editor saves it, which moves its date
              // without changing a word — so the check calls it a conflict and
              // there is nothing to bring back. Listing seven articles where
              // six say "no change" buries the one that matters.
              const moved = back.entries.filter(
                (e) => e.sections.length || e.rows.length || e.metadata.length);
              const same = back.entries.filter((e) => !moved.includes(e));
              return (
                <div className="mt-3 rounded border border-sky-300 bg-sky-50 p-2 text-[11px] text-sky-900">
                  <strong>
                    {moved.length === 0
                      ? "Nothing to bring back"
                      : `World Anvil holds something newer on ${moved.length} article${moved.length === 1 ? "" : "s"}`}
                  </strong>

                  {moved.length > 0 && (
                    <ul className="mt-1.5 space-y-1">
                      {moved.map((e) => (
                        <li key={e.slug}>
                          <label className="flex items-baseline gap-1.5">
                            <input
                              type="checkbox"
                              checked={bringing.has(e.slug)}
                              disabled={busy !== ""}
                              onChange={(ev) => {
                                const next = new Set(bringing);
                                if (ev.target.checked) next.add(e.slug);
                                else next.delete(e.slug);
                                setBringing(next);
                              }}
                            />
                            <span className="font-medium">{e.title}</span>
                          </label>
                          <ul className="ml-5 font-mono text-[11px] text-sky-800">
                            {e.sections.map((label) => (
                              <li key={label}>{label} · the text of the section</li>
                            ))}
                            {e.rows.map((label) => (
                              <li key={label}>{label} · a sidebar value</li>
                            ))}
                            {e.metadata.map((m) => (
                              <li key={m.label}>
                                {m.label} · {m.from} → {m.to}
                              </li>
                            ))}
                          </ul>
                          {e.blank.length > 0 && (
                            <p className="ml-5 text-sky-700">
                              Empty on the site and kept here: {e.blank.join(", ")}
                            </p>
                          )}
                          {e.uncommitted.length > 0 && (
                            <p className="ml-5 text-amber-800">
                              Has work git has not seen; a copy of the file is
                              saved before anything is written.
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}

                  {same.length > 0 && (
                    <p className="mt-2 text-sky-700">
                      {same.length} other{same.length === 1 ? "" : "s"} changed
                      date on the site with nothing to bring back:{" "}
                      {same.map((e) => e.title).join(", ")}. Opening an article
                      in the World Anvil editor saves it, which moves the date
                      without changing the text.
                    </p>
                  )}

                  {back.unreadable.length > 0 && (
                    <p className="mt-1 text-red-800">
                      Could not read:{" "}
                      {back.unreadable.map((u) => `${u.title} (${u.reason})`).join("; ")}
                    </p>
                  )}

                  {moved.length > 0 && (
                    <button
                      onClick={() => void bringBack()}
                      disabled={busy !== "" || bringing.size === 0}
                      className="mt-2 rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
                    >
                      {busy === "pulling"
                        ? "Writing…"
                        : `Write ${bringing.size} article${bringing.size === 1 ? "" : "s"} into the corpus`}
                    </button>
                  )}
                </div>
              );
            })()}

            {brought && (
              <div className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-2 text-[11px] text-emerald-900">
                <strong>
                  Pulled {brought.pulled.length} article
                  {brought.pulled.length === 1 ? "" : "s"}
                </strong>
                <ul className="mt-1 space-y-0.5">
                  {brought.pulled.map((r) => (
                    <li key={r.slug}>
                      {r.slug}: {r.pulled.join(", ")}
                      {r.failed.length > 0 && (
                        <span className="text-red-800">
                          {" "}· did not land: {r.failed.join(", ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
                {brought.quiet.length > 0 && (
                  <p className="mt-1 text-emerald-700">
                    Already matching: {brought.quiet.map((q) => q.slug).join(", ")}
                  </p>
                )}
                {brought.failed.length > 0 && (
                  <p className="mt-1 text-red-800">
                    Failed: {brought.failed.map((f) => `${f.slug} (${f.reason})`).join("; ")}
                  </p>
                )}
                {(brought.pulled.some((r) => r.failed.length === 0) || brought.quiet.length > 0) && (
                  <p className="mt-1 text-emerald-700">
                    Those are off the lists above. Check again to see whether
                    any of them has changes of its own left to send.
                  </p>
                )}
              </div>
            )}

            {plan.categories && (plan.categories.error ? (
              <p className="mt-3 text-[11px] text-red-800">
                The categories could not be read again, so a category moved
                on World Anvil may not be followed yet: {plan.categories.error}
              </p>
            ) : plan.categories.renamed.length > 0 ? (
              <p className="mt-3 text-[11px] text-slate-600">
                {`Followed ${plan.categories.renamed.length} ${
                  plan.categories.renamed.length === 1 ? "category" : "categories"
                } moved or renamed on World Anvil, refiling ${plan.categories.refiled} ${
                  plan.categories.refiled === 1 ? "article" : "articles"
                }${plan.categories.commit?.sha ? ` (${plan.categories.commit.sha})` : ""}: ${
                  plan.categories.renamed.map((r) => `${r.from} is now ${r.to}`).join("; ")
                }.`}
              </p>
            ) : null)}

            {plan.states && (plan.states.error ? (
              <p className="mt-3 text-[11px] text-red-800">
                Who can see each article could not be read, so a file may still
                say public or private where the site now says otherwise:{" "}
                {plan.states.error}
              </p>
            ) : plan.states.updated.length > 0 ? (
              <p className="mt-3 text-[11px] text-slate-600">
                {`Updated ${plan.states.updated.length} ${
                  plan.states.updated.length === 1 ? "article's" : "articles'"
                } public/private setting from World Anvil${
                  plan.states.commit?.sha ? ` (${plan.states.commit.sha})` : ""
                }: ${plan.states.updated
                  .map((u) => `${u.title} is ${u.state}${u.draft ? ", Draft" : ""}`)
                  .join("; ")}.`}
              </p>
            ) : null)}

            {plan.entries.some((e) => e.settled) && (
              <p className="mt-3 text-[11px] text-slate-500">
                Changed on World Anvil only where a push never writes, so taken
                as read and not a conflict any more:{" "}
                {plan.entries.filter((e) => e.settled).map((e) => e.title).join(", ")}.
                Opening an article in the World Anvil editor saves it, and
                adding a picture changes it, and neither is anything a push
                could overwrite.
              </p>
            )}

            {quiet.length > 0 && (
              <p className="mt-3 text-[11px] text-slate-400">
                Already matching: {quiet.map((e) => e.title).join(", ")}
              </p>
            )}

            {plan.unreadable.length > 0 && (
              <div className="mt-3 rounded border border-red-200 bg-red-50 p-2 text-[11px] text-red-800">
                Could not read: {plan.unreadable.map((u) => `${u.title} (${u.reason})`).join("; ")}
              </div>
            )}

            {plan.histories && (
              <Timelines
                found={plan.histories}
                skipped={skipped}
                busy={busy !== ""}
                onToggle={(id) =>
                  setSkipped((was) => {
                    const next = new Set(was);
                    if (next.has(id)) next.delete(id);
                    else next.add(id);
                    return next;
                  })}
                onSend={(entries) => void sendTimelines(entries)}
              />
            )}
          </>
        )}

        {uncreated.length > 0 && (
          <div className="mt-4 rounded border border-sky-200 bg-sky-50 p-3 text-xs">
            <p className="mb-2 text-slate-700">
              <strong>
                {uncreated.length} article
                {uncreated.length === 1 ? " exists" : "s exist"} here and not
                on World Anvil.
              </strong>{" "}
              A push has nothing to send for one until it has been created.
              Each arrives as its file says: private and a Draft unless
              another was chosen when it was made.
            </p>
            <div className="mb-1 flex gap-3">
              <button
                onClick={() => setMaking(new Set(uncreated.map((u) => u.slug)))}
                className="text-slate-500 underline"
              >
                all
              </button>
              <button
                onClick={() => setMaking(new Set())}
                className="text-slate-500 underline"
              >
                none
              </button>
            </div>
            {uncreated.map((u) => (
              <label
                key={u.slug}
                className="flex items-baseline gap-3 border-b border-sky-100 py-1 last:border-0"
              >
                <input
                  type="checkbox"
                  checked={making.has(u.slug)}
                  onChange={() =>
                    setMaking((was) => {
                      const next = new Set(was);
                      if (next.has(u.slug)) next.delete(u.slug);
                      else next.add(u.slug);
                      return next;
                    })
                  }
                />
                <span className="w-52 shrink-0 truncate font-medium">
                  {u.title}
                </span>
                <span className="text-slate-500">{u.template}</span>
              </label>
            ))}
            <button
              onClick={make}
              disabled={busy !== "" || making.size === 0}
              className="mt-2 rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
            >
              {busy === "creating"
                ? "Creating…"
                : `Create ${making.size} on World Anvil`}
            </button>
          </div>
        )}

        {result && (
          <div className="space-y-2 text-xs">
            {/* A run where everything failed used to head itself "Pushed 0
                articles, all verified on the site." in green, with the
                failures underneath in red. The headline says the outcome. */}
            <p
              className={`font-medium ${
                result.failed.length === 0
                  ? "text-emerald-800"
                  : result.pushed.length === 0
                    ? "text-red-800"
                    : "text-amber-800"
              }`}
            >
              {result.pushed.length > 0
                ? `Pushed ${result.pushed.length} article${
                    result.pushed.length === 1 ? "" : "s"
                  }${result.verified ? ", all verified on the site." : "."}`
                : result.failed.length > 0
                  ? "Nothing was pushed."
                  : "Nothing needed pushing."}
              {result.failed.length > 0 &&
                ` ${result.failed.length} failed.`}
              <HomepageNote result={result.homepage} />
            </p>
            {result.pushed.map((r) => (
              <p key={r.slug} className="text-slate-600">
                <span className="font-medium">{r.slug}</span> · {r.pushed.join(", ")}
                {r.failed.length > 0 && (
                  <span className="text-red-700"> · {r.failed.join(", ")} did not land</span>
                )}
                {r.commit?.committed ? (
                  <span className="text-slate-400"> · {r.commit.sha}</span>
                ) : r.commit && r.commit.reason !== "nothing to commit" ? (
                  <span className="text-amber-700"> · not committed: {r.commit.reason}</span>
                ) : null}
              </p>
            ))}
            {result.skipped.length > 0 && (
              <p className="text-slate-400">
                Nothing to send for: {result.skipped.map((s) => s.slug).join(", ")}
              </p>
            )}
            {result.failed.length > 0 && (
              <div className="rounded border border-red-200 bg-red-50 p-2 text-red-800">
                {result.failed.map((f) => (
                  <p key={f.slug}>
                    <span className="font-medium">{f.slug}</span>: {f.reason}
                  </p>
                ))}
              </div>
            )}
          </div>
        )}

        <PendingParentLinks
          job={job}
          busy={busy !== ""}
          onStart={() => void begin("parents", {})}
        />

        <CoverSettings
          job={job}
          busy={busy !== ""}
          onStart={() => void begin("covers", {})}
        />

        {!plan && !result && busy === "" && (
          <p className="text-sm text-slate-400">
            Press Check to see what a push would send.
          </p>
        )}
      </div>
    </div>
  );
}

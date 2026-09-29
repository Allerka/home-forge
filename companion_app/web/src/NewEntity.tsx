import { useEffect, useState } from "react";
import type { Detail } from "./api";
import { createEntity, listCategories, listFolders, readable } from "./api";

type Folder = {
  folder: string;
  count: number;
  template: string | null;
  /** What most of the folder is filed under, as a suggestion. */
  category: string;
  categoryShare: number;
};

/**
 * Creating is local only. A canon.md appears on disk; putting it on World Anvil
 * is a separate, later act, so nothing reaches the site by starting a draft.
 */
export default function NewEntity({
  onCreated,
  onClose,
}: {
  onCreated: (detail: Detail) => void;
  onClose: () => void;
}) {
  const [folders, setFolders] = useState<Folder[]>([]);
  const [templates, setTemplates] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState("");
  const [template, setTemplate] = useState("");
  const [era, setEra] = useState("post-fall");
  const [category, setCategory] = useState("");
  // How it goes onto World Anvil when it is created there. Every article used
  // to go as a private Draft, and a Draft is kept from readers whatever its
  // state, so each had to be switched twice once it was up.
  const [state, setState] = useState<"private" | "public">("private");
  const [draft, setDraft] = useState(true);
  const [paths, setPaths] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listFolders()
      .then((r) => {
        setFolders(r.folders);
        setTemplates(r.templates);
        const first = r.folders.find((f) => f.count > 0);
        if (first) {
          setFolder(first.folder);
          setTemplate(first.template ?? r.templates[0]);
          setCategory(first.category);
        }
      })
      .catch((e) => setError(readable(e)));
    listCategories()
      .then((r) => setPaths(r.categories.map((c) => c.path)))
      .catch(() => {});
  }, []);

  // Picking a folder suggests the template and the category most of its
  // entities already use. Both are suggestions and both are on screen: a new
  // character is usually not one of the fifty-six lineage stubs, which are
  // what makes their category the commonest in that folder.
  function chooseFolder(next: string) {
    setFolder(next);
    const match = folders.find((f) => f.folder === next);
    if (match?.template) setTemplate(match.template);
    setCategory(match?.category ?? "");
  }

  const suggestion = folders.find((f) => f.folder === folder);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      onCreated(await createEntity({ title, template, folder, era, category, state, draft }));
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  const slug = title
    .normalize("NFKD")
    .replace(/[̀-ͯ'’]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

  return (
    <div className="fixed inset-0 z-10 flex items-start justify-center bg-slate-900/40 p-12">
      <div className="w-[34rem] rounded-lg bg-white p-5 shadow-xl">
        <h2 className="mb-4 text-base font-semibold">New entity</h2>

        <label className="mb-3 block">
          <span className="mb-1 block text-xs font-medium text-slate-600">Title</span>
          <input
            autoFocus
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="The Green Plague"
            className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm outline-none focus:border-slate-500"
          />
          {slug && (
            <span className="mt-1 block font-mono text-[11px] text-slate-400">
              {folder}/{slug}/canon.md
            </span>
          )}
        </label>

        <div className="mb-4 grid grid-cols-3 gap-3">
          <label className="col-span-2">
            <span className="mb-1 block text-xs font-medium text-slate-600">Folder</span>
            <select
              value={folder}
              onChange={(e) => chooseFolder(e.target.value)}
              className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
            >
              {folders.map((f) => (
                <option key={f.folder} value={f.folder}>
                  {f.folder} ({f.count})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="mb-1 block text-xs font-medium text-slate-600">Era</span>
            <select
              value={era}
              onChange={(e) => setEra(e.target.value)}
              className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
            >
              <option value="post-fall">post-fall</option>
              <option value="pre-fall">pre-fall</option>
              <option value="both">both</option>
            </select>
          </label>
        </div>

        <label className="mb-4 block">
          <span className="mb-1 flex items-baseline gap-2 text-xs font-medium text-slate-600">
            World Anvil category
            {suggestion?.category && category === suggestion.category && (
              <span className="font-normal text-slate-400">
                · what {suggestion.categoryShare > 0.99 ? "all" : "most"} of{" "}
                {folder.split("/").pop()} is filed under
              </span>
            )}
          </span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
          >
            <option value="">(none, file it later)</option>
            {paths.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>

        <label className="mb-4 block">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            World Anvil template
          </span>
          <select
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
            className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
          >
            {templates.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>

        {error && (
          <p className="mb-3 rounded border border-red-200 bg-red-50 p-2 text-xs text-red-800">
            {error}
          </p>
        )}

        <div className="mb-4 grid grid-cols-3 gap-3">
          <label>
            <span className="mb-1 block text-xs font-medium text-slate-600">
              On World Anvil
            </span>
            <select
              value={state}
              onChange={(e) => setState(e.target.value as "private" | "public")}
              className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm"
            >
              <option value="private">Private</option>
              <option value="public">Public</option>
            </select>
          </label>
          <label className="col-span-2 flex items-end gap-2 pb-1.5 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={draft}
              onChange={(e) => setDraft(e.target.checked)}
            />
            Draft
            <span className="text-[11px] text-slate-400">· kept from readers while it is one</span>
          </label>
        </div>

        <p className="mb-4 text-[11px] text-slate-500">
          Writes the file only. Putting it on World Anvil is a separate step, and
          it goes out {state}
          {draft ? " and as a Draft" : ", not a Draft"} when you take it.
          {state === "public" && !draft
            ? " Readers can see it once the world itself is public."
            : " Readers will not see it until it is public and out of Draft."}
        </p>

        <div className="flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            onClick={create}
            disabled={busy || !title.trim() || !folder || !template}
            className="rounded bg-slate-800 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
          >
            {busy ? "Creating…" : "Create"}
          </button>
        </div>
      </div>
    </div>
  );
}

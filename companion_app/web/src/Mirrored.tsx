import type { Mirrored as Row } from "./api";

/**
 * Sidebar values World Anvil fills in from other articles pointing at this one.
 *
 * They show on the site and are set somewhere else, so they are listed here
 * read-only, each saying where it is set. Norlish's Members are every person
 * whose Ethnicity is Norlish; changing one means opening that person.
 */
export default function Mirrored({ rows }: { rows: Row[] }) {
  if (rows.length === 0) return null;
  return (
    <section
      aria-label="Filled in from other articles"
      className="mb-6 rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-xs"
    >
      <h3 className="mb-1 font-semibold text-slate-700">Filled in from other articles</h3>
      <p className="mb-2 text-[11px] text-slate-500">
        World Anvil shows these in the sidebar and fills them itself, so they are
        set on the other article. As of the last time the article was read.
      </p>
      <dl className="space-y-1.5">
        {rows.map((r) => (
          <div key={r.key}>
            <dt className="text-slate-600">
              <span className="font-medium">{r.label}</span>{" "}
              <span className="text-[11px] text-slate-400">· from {r.from}</span>
            </dt>
            <dd className="text-slate-800">{r.titles.join(", ")}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

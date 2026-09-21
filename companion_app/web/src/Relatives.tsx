import type { Relative } from "./api";

/**
 * The parents World Anvil holds for this article.
 *
 * Read-only, like the pictures beside it and for the same reason: they are set
 * in the character relationships panel on the site, not in the article's own
 * fields, so there is nothing in the canon file for them to be edited in. That
 * panel also holds spouses, siblings and children, and the API returns none of
 * those at any granularity — parents are the part of it this can see.
 *
 * A parent that is an entity here opens; one that is not is named and left.
 */
export default function Relatives({
  relatives,
  onOpen,
}: {
  relatives: Relative[];
  onOpen: (slug: string) => void;
}) {
  if (relatives.length === 0) return null;
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px]">
      <span className="font-medium text-slate-500">
        {relatives.length === 1 ? "Parent" : "Parents"}
      </span>
      {relatives.map((one) => (
        <span key={one.key} className="text-slate-600">
          {one.slug ? (
            <button
              onClick={() => onOpen(one.slug!)}
              className="text-sky-700 hover:underline"
            >
              {one.title}
            </button>
          ) : (
            <span title="No entity here carries that article">{one.title}</span>
          )}
          {one.label !== "Parent" && (
            <span className="text-slate-400"> · {one.label.toLowerCase()}</span>
          )}
        </span>
      ))}
      <span className="ml-auto text-slate-400">
        from the site's relationships panel · not editable here
      </span>
    </div>
  );
}

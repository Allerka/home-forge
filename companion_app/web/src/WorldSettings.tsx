import { useState } from "react";
import type { WorldSettingGroup, WorldStatus } from "./api";
import { readable, saveSettings } from "./api";
import { useStored } from "./prefs";
import { useBoxSize } from "./boxSize";

/**
 * The world's own settings, as World Anvil's configuration pages hold them.
 *
 * Nothing here has a file behind it. The prose below this on the page is in
 * the corpus because it is prose; an era's name and a day number are not, and
 * a markdown file holding one word each would be a worse record than the
 * site's own. So these are read and written where they live.
 *
 * Because the site is the only copy, every change carries the value the page
 * was shown. The backend reads the world again before writing and drops a
 * change whose value has moved since, rather than writing over whatever
 * happened in the meantime.
 */

/** What a box should say, given the live value and anything typed over it. */
function current(draft: Record<string, string>, key: string, value: string) {
  return draft[key] ?? value;
}

function Field({
  group,
  field,
  value,
  onChange,
}: {
  group: WorldSettingGroup;
  field: WorldSettingGroup["fields"][number];
  value: string;
  onChange: (next: string) => void;
}) {
  const box =
    "w-full rounded border border-slate-300 px-2 py-1 text-xs outline-none focus:border-slate-500";
  // Called whatever the kind, since a hook cannot sit behind the returns
  // below. Only a text setting's box uses it.
  const size = useBoxSize(`worldSetting.${field.key}`, 3);

  if (field.kind === "read") {
    return (
      <p className="mt-0.5 min-h-[1.5rem] rounded border border-dashed border-slate-200 px-2 py-1 text-xs text-slate-500">
        {field.shown || "—"}
      </p>
    );
  }

  if (field.kind === "switch") {
    // No label element of its own: the field's name above already carries
    // `htmlFor`, and a second label for one input is one too many for
    // anything reading the page by its labels.
    return (
      <p className="mt-0.5 flex items-center gap-2 text-xs text-slate-600">
        <input
          id={field.key}
          type="checkbox"
          checked={value === "true"}
          onChange={(e) => onChange(e.target.checked ? "true" : "false")}
        />
        <span>{value === "true" ? "on" : "off"}</span>
      </p>
    );
  }

  if (field.kind === "choice") {
    return (
      <select id={field.key} value={value} onChange={(e) => onChange(e.target.value)}
              className={box}>
        <option value="">not set</option>
        {field.choices.map((one) => (
          <option key={one} value={one}>{one}</option>
        ))}
      </select>
    );
  }

  if (field.kind === "text") {
    return (
      <textarea
        id={field.key}
        {...size}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`${box} font-sans leading-snug`}
      />
    );
  }

  if (field.kind === "month" && group.months.length > 0) {
    return (
      <select id={field.key} value={value} onChange={(e) => onChange(e.target.value)}
              className={box}>
        <option value="">not set</option>
        {group.months.map((month) => (
          <option key={month.place} value={String(month.place)}>
            {month.place} — {month.name}
            {month.days ? ` (${month.days} days)` : ""}
          </option>
        ))}
      </select>
    );
  }

  if (field.kind === "calendar") {
    return (
      <select id={field.key} value={value} onChange={(e) => onChange(e.target.value)}
              className={box}>
        <option value="">none</option>
        {group.calendars.map((calendar) => (
          <option key={calendar.id} value={calendar.id}>
            {calendar.title ?? calendar.id}
          </option>
        ))}
      </select>
    );
  }

  return (
    <input
      id={field.key}
      type={field.kind === "number" ? "number" : "text"}
      min={field.kind === "number" ? 1 : undefined}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={box}
    />
  );
}

export default function WorldSettings({
  groups,
  onSaved,
}: {
  groups: WorldSettingGroup[];
  onSaved: (next: WorldStatus) => void;
}) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  // Sixty-odd settings would bury the prose under them, so each group folds
  // and which ones are open is remembered. The era block starts open because
  // it is the one with something missing from it.
  const [shown, setShown] = useStored<string[]>("worldSettingsOpen", ["era"]);
  const open = new Set(shown);

  const keep = (group: string, isOpen: boolean) => {
    if (isOpen === open.has(group)) return;
    setShown(isOpen ? [...shown, group] : shown.filter((g) => g !== group));
  };

  const changedIn = (group: WorldSettingGroup) =>
    group.fields.filter((f) => current(draft, f.key, f.value) !== f.value);

  async function send(group: WorldSettingGroup) {
    const mine = Object.fromEntries(
      changedIn(group).map((f) => [f.key, { was: f.value, now: draft[f.key] }]),
    );
    if (!Object.keys(mine).length) return;
    setBusy(group.group);
    setError(null);
    setSaid(null);
    try {
      const next = await saveSettings(mine);
      onSaved(next);
      setDraft((was) => {
        const left = { ...was };
        for (const key of Object.keys(mine)) delete left[key];
        return left;
      });
      const sent = next.sent ?? [];
      const held = next.held ?? [];
      const lost = next.notKept ?? [];
      const parts: string[] = [];
      if (sent.length) parts.push(`Sent ${sent.map((s) => s.label).join(", ")}.`);
      if (!sent.length && !held.length && !lost.length) {
        parts.push("World Anvil already said that.");
      }
      for (const one of held) parts.push(`${one.label} was held back: ${one.why}`);
      if (lost.length) {
        parts.push(
          `World Anvil did not keep ${lost.map((s) => s.label).join(", ")}.`,
        );
      }
      if (held.length || lost.length) setError(parts.join(" "));
      else setSaid(parts.join(" "));
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      {error && <p className="bg-amber-50 px-1 py-2 text-xs text-amber-900">{error}</p>}
      {said && <p className="bg-emerald-50 px-1 py-2 text-xs text-emerald-900">{said}</p>}

      {groups.map((group) => {
        const moved = changedIn(group);
        // A month is named by a calendar, and the world need not be pointed at
        // one. When it is not and there is only one to mean, say which.
        const pointed = group.fields.find((f) => f.kind === "calendar");
        const adrift =
          pointed !== undefined && pointed.empty && group.calendars.length === 1;
        return (
          <details key={group.group} open={open.has(group.group)}
                   onToggle={(e) => keep(group.group, e.currentTarget.open)}>
            <summary className="cursor-pointer text-sm font-semibold marker:text-slate-400">
              {group.title}
              <span className="ml-2 font-normal text-[11px] text-slate-400">
                {group.fields.length} fields
              </span>
            </summary>
            <p className="mb-2 flex items-baseline gap-2 text-[11px] text-slate-400">
              <span>{group.blurb} Held on World Anvil; no file behind them.</span>
              {moved.length > 0 && (
                <button
                  onClick={() => void send(group)}
                  disabled={busy === group.group}
                  className="rounded bg-slate-800 px-2 py-0.5 font-medium text-white disabled:opacity-50"
                >
                  {busy === group.group
                    ? "Sending…"
                    : `Send ${moved.length} to World Anvil`}
                </button>
              )}
            </p>

            {adrift && (
              <p className="mb-2 bg-amber-50 px-2 py-1 text-[11px] text-amber-900">
                No calendar is chosen. This world has one —{" "}
                {group.calendars[0].title} — and its months name the month
                below. Choosing it here is what makes the site agree.
              </p>
            )}

            <ul className="grid grid-cols-2 gap-x-6 gap-y-2 text-xs">
              {group.fields.map((field) => {
                const value = current(draft, field.key, field.value);
                const dirty = value !== field.value;
                const name = "font-medium text-slate-600";
                return (
                  <li key={field.key}>
                    <div className="flex items-baseline gap-2">
                      {/* A read-only field has no input, so nothing for a
                          label to point at. */}
                      {field.kind === "read" ? (
                        <span className={name}>{field.label}</span>
                      ) : (
                        <label htmlFor={field.key} className={name}>
                          {field.label}
                        </label>
                      )}
                      {dirty && <span className="text-amber-700">unsent</span>}
                      {!dirty && field.loose && (
                        <span
                          className="text-slate-400"
                          title="World Anvil answers with this field but declares it nowhere. It will be sent and read back."
                        >
                          undeclared
                        </span>
                      )}
                      {!dirty && !field.loose && field.empty && (
                        <span className="text-slate-300">not set</span>
                      )}
                    </div>
                    <Field
                      group={group}
                      field={field}
                      value={value}
                      onChange={(next) => setDraft({ ...draft, [field.key]: next })}
                    />
                    {field.note && (
                      <p className="mt-0.5 text-[11px] text-slate-400">{field.note}</p>
                    )}
                  </li>
                );
              })}
            </ul>
          </details>
        );
      })}
    </>
  );
}

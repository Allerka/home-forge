import { useCallback, useState } from "react";

/**
 * A view setting that survives a reload, kept in localStorage.
 *
 * View settings only: which rows are shown, not what is being edited. Text
 * waiting to be saved belongs in a file, and the address bar holds which screen
 * is open.
 *
 * Every read and write is guarded. Storage can be unavailable or refuse a
 * write, and a setting that cannot be remembered is not a reason for the
 * editor to fail to open.
 */
const PREFIX = "meridia.";

/** Whether a stored value can stand in for the fallback this setting expects. */
export function sameShape(value: unknown, fallback: unknown): boolean {
  if (Array.isArray(fallback)) return Array.isArray(value);
  if (fallback === null) return value === null;
  if (value === null) return false;
  // An array is `typeof "object"`, so without this a stored array stands in
  // for a settings object and every field of it reads as undefined.
  if (Array.isArray(value)) return false;
  return typeof value === typeof fallback;
}

export function stored<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(PREFIX + key);
    if (raw === null) return fallback;
    const value = JSON.parse(raw) as T;
    // A value written by an older build, or edited by hand. Anything that is
    // not the shape this setting expects is discarded rather than rendered.
    // `typeof null` is "object", so a stored null used to pass for an array
    // and reach code that called .filter on it.
    return sameShape(value, fallback) ? value : fallback;
  } catch {
    return fallback;
  }
}

/** Write one setting. For state this hook does not own, kept here so the
 *  prefix and the guard live in one place. */
export function remember<T>(key: string, value: T): void {
  try {
    window.localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // Nothing to do about it, and nothing worth interrupting for.
  }
}

export function forget(key: string): void {
  try {
    window.localStorage.removeItem(PREFIX + key);
  } catch {
    // As above.
  }
}

export function useStored<T>(key: string, fallback: T): [T, (next: T) => void] {
  const [value, setValue] = useState<T>(() => stored(key, fallback));

  const keep = useCallback(
    (next: T) => {
      setValue(next);
      remember(key, next);
    },
    [key],
  );

  return [value, keep];
}

import { useRef } from "react";
import { useStored } from "./prefs";

/**
 * A text box that keeps the size it was dragged to, after leaving the page and
 * after a reload.
 *
 * The text boxes on articles, in the world's settings and on the Dates page
 * take their size from here. The World page's prose boxes keep theirs the same
 * way under a key of their own, written before this. Until a box is dragged it
 * opens at `rows`; once it is, it opens at the height it was left at. The height is a view setting, kept in the
 * browser's storage under `key`, so each machine remembers its own.
 *
 * Spread the result onto the `<textarea>`.
 */
export function useBoxSize(key: string, rows: number) {
  // 0 is no size chosen.
  const [height, setHeight] = useStored(key, 0);
  const ref = useRef<HTMLTextAreaElement>(null);

  // Taken when the drag ends rather than while it happens. A ResizeObserver
  // could not be watched working in the pane this was tested in, and mouse-up
  // and blur are both moments a resize is finished by.
  function measure() {
    const el = ref.current;
    if (!el) return;
    const now = Math.round(el.offsetHeight);
    if (now > 0 && Math.abs(now - height) > 2) setHeight(now);
  }

  return {
    ref,
    rows: height ? undefined : rows,
    style: height ? { height } : undefined,
    onMouseUp: measure,
    onBlur: measure,
  };
}

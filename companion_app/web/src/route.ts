import { useCallback, useEffect, useState } from "react";

/**
 * What the address bar says, and the only place the current view is kept.
 *
 * The app was one address for every screen, so a reload — which a code change
 * forces — landed back on an empty editor. Deriving the view from the path
 * instead means reload, back, forward and a pasted link all work, and nothing
 * has to be kept in step with a separate piece of state.
 */
export type Route =
  | { kind: "home" }
  | { kind: "entity"; slug: string }
  | { kind: "todo" }
  | { kind: "chronology" }
  | { kind: "publish" }
  | { kind: "images" }
  | { kind: "categories" }
  | { kind: "import" }
  | { kind: "sync" }
  | { kind: "maps" }
  | { kind: "boards" }
  | { kind: "world" };

export function parse(path: string): Route {
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "e" && parts[1]) {
    return { kind: "entity", slug: decodeURIComponent(parts[1]) };
  }
  if (parts[0] === "todo") return { kind: "todo" };
  if (parts[0] === "chronology") return { kind: "chronology" };
  if (parts[0] === "publish") return { kind: "publish" };
  if (parts[0] === "images") return { kind: "images" };
  if (parts[0] === "categories") return { kind: "categories" };
  if (parts[0] === "import") return { kind: "import" };
  if (parts[0] === "sync") return { kind: "sync" };
  if (parts[0] === "maps") return { kind: "maps" };
  if (parts[0] === "boards") return { kind: "boards" };
  if (parts[0] === "world") return { kind: "world" };
  return { kind: "home" };
}

export function href(route: Route): string {
  switch (route.kind) {
    case "entity":
      return `/e/${encodeURIComponent(route.slug)}`;
    case "home":
      return "/";
    default:
      return `/${route.kind}`;
  }
}

/**
 * The current route, and a way to change it.
 *
 * `confirmLeave` is asked before a back or forward press takes effect, since
 * those are the one navigation the app cannot intercept beforehand. Saying no
 * puts the entry back, which is the closest the History API allows to
 * cancelling.
 */
export function useRoute(
  confirmLeave?: (from: Route, to: Route) => boolean,
): [Route, (next: Route, replace?: boolean) => void] {
  const [route, setRoute] = useState<Route>(() => parse(window.location.pathname));

  const go = useCallback((next: Route, replace = false) => {
    const url = href(next);
    if (url !== window.location.pathname) {
      window.history[replace ? "replaceState" : "pushState"]({}, "", url);
    }
    setRoute(next);
  }, []);

  useEffect(() => {
    function onPop() {
      const next = parse(window.location.pathname);
      if (confirmLeave && !confirmLeave(route, next)) {
        window.history.pushState({}, "", href(route));
        return;
      }
      setRoute(next);
    }
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [route, confirmLeave]);

  return [route, go];
}

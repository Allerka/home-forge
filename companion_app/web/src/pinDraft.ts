import type { MapPlace } from "./api";

/** What a map pin's panel edits, and what a save of it sends. */

/** What the panel edits: an existing pin, or one being made. */
export type Draft = {
  id: string | null;
  title: string;
  description: string;
  x: number;
  y: number;
  type: string;
  article: string;
  private: boolean;
};

export function draftOf(place: MapPlace): Draft {
  return {
    id: place.id, title: place.title, description: place.description ?? "",
    x: place.x ?? 0, y: place.y ?? 0, type: place.type ?? "",
    article: place.link && place.link.field !== "targetMap" ? place.link.id : "",
    private: place.state === "private",
  };
}

/** Only what the panel changed, in the shape the backend takes. */
export function changes(was: Draft, now: Draft) {
  const out: { title?: string; description?: string; x?: number; y?: number;
               type?: string; article?: string; private?: boolean } = {};
  if (now.title !== was.title) out.title = now.title;
  if (now.description !== was.description) out.description = now.description;
  if (now.x !== was.x || now.y !== was.y) { out.x = now.x; out.y = now.y; }
  if (now.type !== was.type) out.type = now.type;
  if (now.article !== was.article) out.article = now.article;
  if (now.private !== was.private) out.private = now.private;
  return out;
}

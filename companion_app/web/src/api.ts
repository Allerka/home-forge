export type Entity = {
  slug: string;
  path: string;
  title: string;
  template: string;
  status: string;
  wa_id: string | null;
  wa_state: string | null;
  folder: string;
  words: number;
  dirty: boolean;
};

export type Field = {
  label: string;
  key: string;
  section: string;
  value: string;
};

export type Detail = {
  entity: Omit<Entity, "dirty">;
  fields: Field[];
  sidebar: { label: string; value: string }[];
  frontmatter: Record<string, string>;
};

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${response.status} ${url}: ${detail.slice(0, 200)}`);
  }
  return response.json() as Promise<T>;
}

export function listEntities() {
  return json<{ entities: Entity[]; folders: string[]; templates: string[] }>(
    "/api/entities",
  );
}

export function getEntity(slug: string) {
  return json<Detail>(`/api/entities/${slug}`);
}

export function saveEntity(slug: string, fields: Record<string, string>) {
  return json<Detail>(`/api/entities/${slug}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fields }),
  });
}

export function previewField(slug: string, label: string, value: string) {
  return json<{ bbcode: string }>(`/api/entities/${slug}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ label, value }),
  });
}

# Home Forge — frontend

React, TypeScript and Tailwind through Vite. It is the interface to the FastAPI
backend beside it and does nothing on its own: every route under `/api` is
proxied to `127.0.0.1:8766`, and the backend holds the files and the World Anvil
credentials.

```
npm install
npm run dev
```

Then open http://localhost:5173, with the backend already running.
`../README.md` covers both processes and what the editor does.

The address bar holds which screen is open: `/e/<slug>` for an article, and
`/todo`, `/chronology` and `/publish` for the panels. `route.ts` is the whole of
it — parse, build, and a hook over the History API, with no router dependency.
A reload after a code change comes back to the same article, and a link to one
can be pasted somewhere. Back and forward work, and a back press away from
unsaved text asks first.

`prefs.ts` keeps the view settings — show stubs, search text, only fields with
text — in localStorage, so a reload does not reset how the list is filtered.
View settings only: unsaved text belongs in a file and the open screen is in
the address bar.

`App.tsx` holds the entity list and the field editor. Beside it, one file per
panel: `Sidebar` for the Vital Statistics rows, `Frontmatter`, `Publish` and
`PublishAll` for the World Anvil side, `EntityActions`, `NewEntity`,
`SearchResults`, `Chronology` and `Todo`. `api.ts` holds every call and the
types the backend answers with.

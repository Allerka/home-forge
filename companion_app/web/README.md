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

`App.tsx` holds the entity list and the field editor. Beside it, one file per
panel: `Sidebar` for the Vital Statistics rows, `Frontmatter`, `Publish` and
`PublishAll` for the World Anvil side, `EntityActions`, `NewEntity`,
`SearchResults`, `Chronology` and `Todo`. `api.ts` holds every call and the
types the backend answers with.

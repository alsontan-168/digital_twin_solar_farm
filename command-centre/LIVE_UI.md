# Team Command Centre UI (live.html) and Helio 3D (helio-3d.html)

Added alongside the existing pages; nothing existing was changed except one build line in `build.mjs`.

- `public/live.html` + `src/live/` – the Command Centre: plant status, "Needs you" approvals (human approver),
  every open case with its 6 steps, recovery proof chart, cost / 30-day benefit / payback, simulated drone replay,
  3D map, and an Agents screen (team feed + one chat per agent via `/agent/chat/<pe|ops|mgr>/messages`).
  `src/live/shared/` is its own copy of the shared modules, so `dashboard.html` is not affected.
- `public/helio-3d.html` – the 3D Helio farm (built single file). Its Dashboard tab shows `live.html` when the
  gateway is reachable; opened as a file it plays recorded backend data offline.

Run: `npm run build`, then `VSF_CREDENTIALS=<platform>/var/credentials.json npm run gateway`, and open
http://127.0.0.1:8080/helio-3d.html or http://127.0.0.1:8080/live.html.

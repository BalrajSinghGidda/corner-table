# Hogwarts 🪄 — one app for all of Balraj's Muses

Phase 2 (2026-12-27). One GTK4/libadwaita window, sidebar of Muses,
each a WebKitGTK 6.0 webview with its own NetworkSession
(cookies/storage in `~/.local/share/hogwarts/<id>/`, cache in
`~/.cache/hogwarts/<id>/`), so each stays signed into its own
muse.ai account. All panes preload staggered at startup so
switching is instant, and stay alive after.

- **Theming:** RyoPulse-inspired sidebar (staff cards, per-Muse accent
  identity, profile card), live matugen palette from
  `~/.cache/ryoku/colors.json` (watched, re-applied on change),
  Geologica. System/matugen is the default; the ♥ button toggles
  RyoPulse's pink theme manually (persisted, never default).
- **Sidebar:** fixed width — 200px expanded, 60px collapsed rail —
  never proportional; the webview stack is the only expanding child.
  Collapse with the ⇤ button or Ctrl+B; Muses stay one click away on
  the rail. Collapsed state persists.
- **Roster:** `~/.config/hogwarts/muses.json` (seeded with Dumbledore,
  Hermoine, Ronald on first run). Fields: `id`, `name`, `role`,
  `emoji`, `avatar` (optional image path; emoji/initial fallback),
  `accent` (primary/secondary/tertiary),
  `start_url`. Recruiting Harry = one entry + one sign-in.
- **State:** last Muse, window size and maximized state remembered in
  `~/.local/share/hogwarts/state.json`.
- **Keys:** Ctrl+1–9 switch (dynamic from roster), Ctrl+Tab /
  Ctrl+Shift+Tab cycle.
- **Mod+S** toggles the whole app via `hogwarts-toggle` and its own
  named Umbriel scratchpad (`hogwarts`): focused hides, hidden shows,
  unfocused summons, absent launches. The individual Muse webapps,
  their scratchpads and Mod+H override were removed 2026-12-27 at
  Balraj's word (Mod+H restored to the general scratchpad toggle).

- **Notifications + badges (Phase 2):** web notifications from a Muse
  pane become one coalesced desktop notification per Muse (clicking
  it presents Hogwarts and switches to that Muse) plus an attention
  badge (count pill on the avatar, accent border) on their sidebar
  card — visible in the collapsed rail too, cleared on switch. No
  popup/badge if you're already looking at that Muse; desktop-only
  (no badge) if it's the current pane but the window is hidden or
  unfocused. Notification permission is granted silently for
  muse.ai panes on load. Caveat: this only fires if muse.ai itself
  uses the Notification API; it exposes no unread count in its title
  or favicon, so there is deliberately no title-based badging.

## Run
- `hogwarts` (launcher in ~/.local/bin), the "Hogwarts" desktop entry,
  or Mod+S.

## Notes
- Only explicit link clicks to outside sites open the system browser;
  tracking/pixel navigations are dropped (Phase 0 bug, fixed).
- Cookies persist per Muse in `cookies.sqlite` (Phase 0 bug, fixed);
  do not delete the data dirs or everyone signs in again.
- Permissions (mic/camera/notifications) auto-allowed in prototype.
- User-agent is set to a current Chrome UA (noted deliberately).

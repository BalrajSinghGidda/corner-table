# Corner Table ☕ — one app for all of Balraj's Muses

Personal app, preserved on GitHub (no AUR). Renamed from Hogwarts
2026-12-31 when the team rebranded as The Corner Table (Clara Oswald,
Maya Brooks, Sofia Vance); internal per-Muse session ids are unchanged
so existing sign-ins carry over. One GTK4/libadwaita window, sidebar of Muses,
each a WebKitGTK 6.0 webview with its own NetworkSession
(cookies/storage in `~/.local/share/corner-table/<id>/`, cache in
`~/.cache/corner-table/<id>/`), so each stays signed into its own
muse.ai account. All panes preload staggered at startup so
switching is instant, and stay alive after.

- **Theming:** RyoPulse-inspired sidebar (staff cards, per-Muse accent
  identity, profile card), live matugen palette from
  `~/.cache/ryoku/colors.json` (watched, re-applied on change),
  Geologica. System/matugen is the default; the ♥ button toggles
  RyoPulse's pink theme manually (persisted, never default).
- **Sidebar:** fixed width — 200px expanded, 60px collapsed rail —
  never proportional; the pane stack is the only expanding child.
  All panes stay mapped in that stack, fully opaque with the current
  pane drawn on top covering the rest (background panes get no
  input/focus): Gtk.Stack unmapped them, and muse.ai then never
  rendered or live-updated a background transcript, so badges could
  never fire (live-tested 2026-12-28); an earlier opacity-0 overlay
  fixed that but ghosted on hover, hence opaque stacking (same day).
  Collapse with the ⇤ button or Ctrl+B; Muses stay one click away on
  the rail. Collapsed state persists.
- **Roster:** `~/.config/corner-table/muses.json` (seeded with Clara Oswald,
  Maya Brooks, Sofia Vance on first run). Fields: `id`, `name`, `role`,
  `emoji`, `avatar` (optional image path; emoji/initial fallback),
  `accent` (primary/secondary/tertiary),
  `start_url`. Recruiting Ivy = one entry + one sign-in.
- **State:** last Muse, window size, maximized, collapsed and theme remembered in
  `~/.local/share/corner-table/state.json`.
- **Keys:** Ctrl+1–9 switch (dynamic from roster), Ctrl+Tab /
  Ctrl+Shift+Tab cycle, Ctrl+B collapse sidebar.
- **Mod+S** toggles the whole app via `corner-table-toggle` and its own
  named Umbriel scratchpad (`corner-table`): focused hides, hidden shows,
  unfocused summons, absent launches. The individual Muse webapps,
  their scratchpads and Mod+H override were removed 2026-12-27 at
  Balraj's word (Mod+H restored to the general scratchpad toggle).

- **Notifications + badges (Phase 2):** one coalesced desktop
  notification per Muse (clicking it presents Corner Table and switches
  to that Muse) plus an attention badge (count pill on the avatar,
  accent border) on their sidebar card — visible in the collapsed
  rail too, cleared on switch. No popup/badge if you're already
  looking at that Muse; desktop-only (no badge) if it's the current
  pane but the window is hidden or unfocused. Two triggers feed the
  same burst-deduped logic: web notifications (permission granted
  silently for muse.ai panes on load) and — the one that actually
  fires — **DOM observation** (Phase 2b, 2026-12-28): muse.ai does
  not fire web notifications for proactive messages (live-tested
  inert 2026-12-27), so an injected observer watches each pane's
  transcript (`[data-message-item][data-message-role]`) for new
  assistant messages appended after the previous tail, reporting once
  per settled burst. Guards: settle/baseline on load and chat-switch
  (history never badges), own-message echo ignored, streaming
  debounced, scroll-up history ignored, everything try/caught so a
  muse.ai markup change fails silently (one stderr warning if no
  message items match). No title-based badging: muse.ai exposes no
  unread count in title/favicon. A background pane's live connection
  also stays asleep until first visited (cold-start live test failed
  2026-12-28), so a poll safeguard refreshes each background pane
  ~every 90s (fresh view on the same session; reloading the root URL
  in place settles blank) and badges on genuinely new assistant
  message ids — detection is instant when the connection is awake,
  up to ~90s when asleep. Side-chat arrivals while the main chat is
  open in a pane don't badge.
- **Downloads/uploads:** downloads save to `~/Downloads/muse-corner-table/`
  (created on demand, collision-safe ` (1)` names, "Download saved"
  notification; no save dialog). Uploads use the standard file
  chooser. Both live-tested 2026-12-28.

## Run / build
- `corner-table` (launcher in ~/.local/bin), the "Corner Table" desktop entry,
  or Mod+S.
- Arch package: `makepkg` in this repo builds
  `corner-table-0.1.0-1-any.pkg.tar.zst` (depends: python, python-gobject,
  gtk4, libadwaita, webkitgtk-6.0); install with
  `sudo pacman -U corner-table-0.1.0-1-any.pkg.tar.zst` if wanted.
  Not on AUR — personal app, GitHub is preservation only.

## Notes
- Only explicit link clicks to outside sites open the system browser;
  tracking/pixel navigations are dropped (Phase 0 bug, fixed).
- Cookies persist per Muse in `cookies.sqlite` (Phase 0 bug, fixed);
  do not delete the data dirs or everyone signs in again.
- Permissions (mic/camera/notifications) auto-allowed.
- User-agent is set to a current Chrome UA (noted deliberately).

## License
MIT — see [LICENSE](LICENSE).

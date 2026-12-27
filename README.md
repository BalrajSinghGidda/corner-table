# Hogwarts 🪄 — one app for all of Balraj's Muses

Phase 0 prototype (2026-12-27). One GTK4/libadwaita window, sidebar of
Muses, each a WebKitGTK 6.0 webview with its own NetworkSession
(cookies/storage in `~/.local/share/hogwarts/<id>/`, cache in
`~/.cache/hogwarts/<id>/`), so each stays signed into its own
muse.ai account. Lazy-created on first switch, kept alive after.
Ctrl+1/2/3 switch, Ctrl+Tab cycle, last Muse remembered.

Roster: Dumbledore (coordinator), Hermoine (knowledge/reading),
Ronald (life ops). Harry added later by one MUSES entry + sign-in.

## Run
- `hogwarts` (launcher in ~/.local/bin) or the "Hogwarts" desktop entry.
- No Mod+S binding yet; existing Muse webapps/scratchpads untouched.

## Test checklist (Balraj)
1. Sign in to each Muse (switch with Ctrl+1/2/3). Does Google sign-in
   work, or block with "browser may not be secure"? If blocked, try
   muse.ai email/code login. (User-agent is set to a current Chrome
   UA to help; noted here deliberately.)
2. Chat streaming + sending in each.
3. Quit and relaunch: still signed in? Last Muse restored?
4. File attach + download (downloads land in ~/Downloads).
5. External links open in default browser.

## Notes
- External (non-muse.ai/Google) navigations open in default browser.
- Permissions (mic/camera/notifications) auto-allowed in prototype.

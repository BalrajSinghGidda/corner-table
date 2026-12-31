#!/usr/bin/env python3
"""Corner Table — one window for all of Balraj's Muses.

Phase 1: live matugen theming (RyoPulse-inspired sidebar; pink is a
manual-only option, system/matugen is the default), config-driven
roster (~/.config/corner-table/muses.json), collapsible sidebar
(Ctrl+B), window-state memory, Mod+S toggle (corner-table-toggle + its
own Umbriel scratchpad). Phase 2: web notifications forwarded to the
desktop (coalesced per Muse, click opens that Muse) + attention
badge on the sidebar card, cleared on switch. Phase 2b: DOM
observation — muse.ai does not fire web notifications for proactive
messages (live-tested 2026-12-27, conclusively inert), so an injected
observer watches each pane's transcript for new assistant messages
and feeds the same badge/notification logic. Phase 2c: poll/reload
safeguard — a background pane's live connection stays asleep until
the pane is focused once (live-tested 2026-12-28, cold start), so
background panes are periodically reloaded invisibly and the
assistant ids before/after compared; only genuinely new ids badge.
"""
import json, re, os, sys, time

# Settings pane (2026-12-31): persisted in state.json under
# "settings". Rendering toggles are read here, before WebKit loads,
# because they become WebKit env vars; env vars still override.
SETTINGS_DEFAULTS = {
    "badges": True, "popups": True,
    "compositing": False, "dmabuf": True, "smooth_scrolling": True,
}

def _early_settings():
    try:
        state_path = os.path.join(
            os.environ.get("XDG_DATA_HOME")
            or os.path.join(os.path.expanduser("~"), ".local", "share"),
            "corner-table", "state.json")
        with open(state_path) as f:
            saved = json.load(f).get("settings") or {}
        return {**SETTINGS_DEFAULTS,
                **{k: bool(v) for k, v in saved.items()
                   if k in SETTINGS_DEFAULTS}}
    except Exception:
        return dict(SETTINGS_DEFAULTS)

EARLY_SETTINGS = _early_settings()
# Ghosting fix 2026-12-28 is opaque PaneStack stacking (no
# transparency compositing). DMABUF-disable was applied alongside
# but made the app feel slow (software compositing, 3 mapped
# panes), so it is opt-in only now: CORNER_TABLE_DISABLE_DMABUF=1.
# If ghosting returns, re-enable via that env var.
if os.environ.get("CORNER_TABLE_DISABLE_DMABUF") == "1" \
        or not EARLY_SETTINGS["dmabuf"]:
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
# Text-glitch fix 2026-12-31: words garbled during streaming/popup
# repaints on the Dell (i915, fractional scale 1.2). WebKitGTK's
# compositing-mode damage tracking is the usual culprit; panes are
# opaque-stacked anyway, so paint without compositing mode and keep
# the DMA-BUF renderer (disabling that was the slow path). Opt back
# in with CORNER_TABLE_COMPOSITING=1.
if os.environ.get("CORNER_TABLE_COMPOSITING") == "1":
    pass
elif os.environ.get("CORNER_TABLE_COMPOSITING") == "0" \
        or not EARLY_SETTINGS["compositing"]:
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("WebKit", "6.0")
from gi.repository import Gtk, Adw, WebKit, Gio, GLib, Gdk, Graphene

APP_ID = "ai.muse.CornerTable"
HOME = os.path.expanduser("~")
DATA = os.path.join(GLib.get_user_data_dir(), "corner-table")
CACHE = os.path.join(GLib.get_user_cache_dir(), "corner-table")
STATE = os.path.join(DATA, "state.json")
CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "corner-table")
ROSTER_FILE = os.path.join(CONFIG_DIR, "muses.json")
COLORS_JSON = os.path.join(HOME, ".cache", "ryoku", "colors.json")

DOWNLOAD_DIR = os.path.join(HOME, "Downloads", "muse-corner-table")

def download_destination(suggested, base=None):
    """Final path for a download: ~/Downloads/muse-corner-table/<name>,
    dir created on demand, suggested name sanitised to a bare
    filename (no traversal), collisions get " (1)", " (2)", ...
    before the extension instead of overwriting."""
    base = base or DOWNLOAD_DIR
    name = os.path.basename((suggested or "").replace("\\", "/")).strip()
    name = name.replace("\x00", "")
    if name in ("", ".", ".."):
        name = "download"
    os.makedirs(base, exist_ok=True)
    stem, ext = os.path.splitext(name)
    path = os.path.join(base, name)
    n = 1
    while os.path.exists(path):
        path = os.path.join(base, f"{stem} ({n}){ext}")
        n += 1
    return path
SIDEBAR_EXPANDED = 200
SIDEBAR_COLLAPSED = 60
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")

# Seeded to ~/.config/corner-table/muses.json on first run; after that the
# file is the roster. Recruiting = one entry there + one sign-in.
# "avatar" is an optional image path (decision still open; emoji/initial
# is the fallback), "accent" is primary/secondary/tertiary (per-Muse
# identity colour from the palette), "start_url" defaults to muse.ai.
DEFAULT_MUSES = [
    {"id": "dumbledore", "name": "Clara Oswald", "role": "Coordinator",
     "emoji": "☕", "avatar": "", "accent": "primary", "start_url": "https://muse.ai"},
    {"id": "hermoine", "name": "Maya Brooks", "role": "Knowledge · reading",
     "emoji": "🌿", "avatar": "", "accent": "tertiary", "start_url": "https://muse.ai"},
    {"id": "ronald", "name": "Sofia Vance", "role": "Life ops",
     "emoji": "🧡", "avatar": "", "accent": "secondary", "start_url": "https://muse.ai"},
]

def load_roster():
    """Roster from muses.json, seeding it with the current staff if absent."""
    try:
        with open(ROSTER_FILE) as f:
            raw = json.load(f)
        muses, seen = [], set()
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict):
                continue
            mid = str(entry.get("id", "")).strip()
            name = str(entry.get("name", "")).strip()
            if not mid or not name or mid in seen:
                continue
            if not all(c.isalnum() or c in "-_" for c in mid):
                continue
            seen.add(mid)
            muses.append({
                "id": mid, "name": name,
                "role": str(entry.get("role", "")),
                "emoji": str(entry.get("emoji", "")),
                "avatar": os.path.expanduser(str(entry.get("avatar", ""))),
                "accent": (str(entry.get("accent", "")).lower()
                           if str(entry.get("accent", "")).lower()
                           in ("primary", "secondary", "tertiary")
                           else ("primary", "tertiary", "secondary")[index % 3]),
                "start_url": str(entry.get("start_url") or "https://muse.ai"),
            })
        if muses:
            return muses
    except FileNotFoundError:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(ROSTER_FILE, "w") as f:
                json.dump(DEFAULT_MUSES, f, indent=2, ensure_ascii=False)
                f.write("\n")
        except Exception:
            pass
    except Exception:
        pass
    return [dict(m) for m in DEFAULT_MUSES]

# --- Live matugen theme (same pattern as Ryonotes/Ryopages) ---------------

FALLBACK = {
    "background": "#080c0d", "surface": "#080c0d",
    "surfaceContainerLowest": "#040607", "surfaceContainerLow": "#111516",
    "surfaceContainer": "#15191a", "surfaceContainerHigh": "#1f2425",
    "surfaceContainerHighest": "#2a2f30", "onSurface": "#dde2e4",
    "onSurfaceVariant": "#bdc6c8", "primary": "#80d0df",
    "onPrimary": "#002c33", "primaryContainer": "#00454f",
    "onPrimaryContainer": "#9eedfd", "secondary": "#bdc6c8",
    "onSecondary": "#283032", "onTertiary": "#482a08",
    "secondaryContainer": "#2a2f30", "onSecondaryContainer": "#dde2e4",
    "tertiary": "#ecbb92", "tertiaryContainer": "#3a2a1c",
    "onTertiaryContainer": "#ecbb92", "outline": "#858e90",
    "outlineVariant": "#394244", "error": "#fcb2a9",
}

# RyoPulse's pink theme, matched: near-black plum, red-pink accent.
# Manual option only; system/matugen stays the default.
PINK_OVERRIDES = {
    "background": "#070304", "surface": "#070304",
    "surfaceContainerLowest": "#0d0608", "surfaceContainerLow": "#150a0e",
    "surfaceContainer": "#1c0e13", "surfaceContainerHigh": "#2a151d",
    "surfaceContainerHighest": "#381c26", "onSurface": "#ffffff",
    "onSurfaceVariant": "#b8a6ab", "primary": "#ff3355",
    "onPrimary": "#ffffff", "primaryContainer": "#ff3355",
    "onPrimaryContainer": "#ffffff", "secondary": "#ffb3c2",
    "onSecondary": "#5c1020", "onTertiary": "#5c1020",
    "secondaryContainer": "#381c26", "onSecondaryContainer": "#ffb3c2",
    "tertiary": "#ffb3c2", "tertiaryContainer": "#381c26",
    "onTertiaryContainer": "#ffb3c2", "outline": "#8a5a68",
    "outlineVariant": "#3a1f28",
}

def load_palette(mode="system"):
    try:
        with open(COLORS_JSON) as f:
            data = json.load(f)
        palette = {**FALLBACK,
                   **{k: v for k, v in data.items() if isinstance(v, str)}}
    except Exception:
        palette = dict(FALLBACK)
    if mode == "pink":
        palette.update(PINK_OVERRIDES)
    return palette

def css_for(p, style="tendril"):
    # Tendril/Lithic design language, tokens from RyoPulse's own
    # implementation (ryopulse/native theme.py lithic style, Balraj
    # 2026-12-31): cut corners
    # (GTK CSS cannot clip a chamfer, so square 0-radius is the honest
    # equivalent, as in RyoPulse's lithic style), hard outline borders,
    # mono type, flat panels. Palette stays matugen/system (pink
    # manual) so the app follows the wallpaper; tendril's signature
    # palette would fight that, shape/type carry the language.
    # RyoPulse tokens: tendril = 14px cards, 8px nav, 32px avatar,
    # Geologica, soft outlineVariant; lithic = zero radius, hard
    # outline, mono. Same colour distribution either way.
    lithic = style == "lithic"
    r_card = "0px" if lithic else "14px"
    r_nav = "0px" if lithic else "8px"
    r_avatar = "0px" if lithic else "32px"
    font = "monospace" if lithic else "Geologica, sans-serif"
    border = p['outline'] if lithic else p['outlineVariant']
    accents = ""
    for name in ("primary", "secondary", "tertiary"):
        accents += f"""
    .corner-table-accent-{name}.selected {{ border-color: {p[name]}; }}
    .corner-table-accent-{name}.selected .corner-table-avatar {{
        background: {p[name + 'Container']}; border-color: {p[name]}; }}
    .corner-table-accent-{name}.selected .corner-table-key {{ color: {p[name]}; }}
    .corner-table-accent-{name}:hover {{ border-color: {p[name]}; }}
    .corner-table-accent-{name}.attention {{ border-color: {p[name]}; }}
    .corner-table-accent-{name} .corner-table-badge {{
        background: {p[name]}; color: {p['on' + name.capitalize()]}; }}
    """
    return f"""
    window, label, button {{ font-family: {font}; }}
    .corner-table-window {{ background: {p['background']}; color: {p['onSurface']}; }}
    .corner-table-sidebar {{ background: {p['background']};
        border-right: 1px solid {border}; padding: 14px 8px; }}
    .corner-table-sidebar.collapsed {{ padding: 14px 8px; }}
    .corner-table-title {{ font-size: 12pt; font-weight: 700; letter-spacing: 1px;
        color: {p['onSurface']}; }}
    .corner-table-title-mark {{ color: {p['primary']}; font-weight: 700;
        font-size: 13pt; }}
    .corner-table-subtitle {{ font-size: 7.5pt; color: {p['onSurfaceVariant']}; }}
    .corner-table-section {{ font-family: monospace; font-size: 8pt;
        letter-spacing: 2px; color: {p['outline']}; margin-top: 16px; }}
    .corner-table-section-num {{ color: {p['primary']}; }}
    .corner-table-rule {{ background: {p['outlineVariant']}; min-height: 1px;
        margin: 6px 0 10px 0; }}
    .corner-table-muse {{ background: transparent;
        border: none; box-shadow: none;
        border-radius: 0px; padding: 7px 8px; margin: 3px 0;
        color: {p['onSurfaceVariant']}; }}
    .corner-table-muse:hover {{ background: transparent;
        color: {p['onSurface']}; }}
    .corner-table-muse.selected {{ background: transparent;
        color: {p['onSurface']}; }}
    .corner-table-sidebar.collapsed .corner-table-muse {{ padding: 6px 4px; }}
    .corner-table-sidebar.collapsed .corner-table-card {{ padding: 6px; }}
    .corner-table-avatar {{ background: {p['surfaceContainerHighest']};
        border: 1px solid {border}; border-radius: {r_card};
        min-width: 30px; min-height: 30px; font-size: 13pt; }}
    .corner-table-avatar-img {{ border-radius: {r_avatar}; }}
    .corner-table-name {{ font-size: 10.5pt; font-weight: 700; }}
    .corner-table-role {{ font-size: 8pt; color: {p['onSurfaceVariant']}; }}
    .corner-table-muse.selected .corner-table-role {{ color: {p['onSurfaceVariant']}; }}
    .corner-table-key {{ font-family: monospace; font-size: 7.5pt;
        color: {p['outline']}; }}
    .corner-table-badge {{ border-radius: {r_avatar}; min-width: 16px;
        min-height: 16px; padding: 0 4px; font-size: 7.5pt;
        font-weight: 700; }}
    .corner-table-card {{ background: transparent;
        border: none; border-radius: 0px;
        padding: 10px; }}
    .corner-table-card:hover {{ border-color: {p['primary']}; }}
    .corner-table-profile-name {{ font-size: 9.5pt; font-weight: 700;
        color: {p['onSurface']}; }}
    .corner-table-profile-sub {{ font-size: 8.5pt; color: {p['primary']}; }}
    .corner-table-avatar-small {{ background: {p['primaryContainer']};
        color: {p['onPrimaryContainer']}; border-radius: {r_avatar};
        font-size: 10pt; font-weight: 700; min-width: 28px; min-height: 28px; }}
    .corner-table-tool {{ background: transparent; border: 1px solid transparent;
        box-shadow: none; border-radius: {r_nav}; padding: 5px 7px;
        color: {p['onSurfaceVariant']}; font-size: 10pt; }}
    .corner-table-tool:hover {{ background: {p['surfaceContainerLow']};
        border-color: {p['outlineVariant']}; color: {p['onSurface']}; }}
    .corner-table-tool.active {{ color: {p['primary']};
        border-color: {p['primary']}; }}
    .corner-table-hint {{ font-family: monospace; font-size: 7.5pt;
        color: {p['onSurfaceVariant']}; }}
    .corner-table-close {{ background: transparent; border: none;
        box-shadow: none; border-radius: {r_avatar}; padding: 2px 6px;
        color: {p['outline']}; font-size: 9pt; }}
    .corner-table-close:hover {{ background: {p['surfaceContainerHigh']};
        color: {p['onSurface']}; }}
    .corner-table-add {{ background: transparent;
        border: none; box-shadow: none;
        border-radius: 0px; padding: 7px 8px; margin: 3px 0;
        color: {p['onSurfaceVariant']}; }}
    .corner-table-add:hover {{ background: transparent;
        color: {p['onSurface']}; }}
    .corner-table-settings-entry {{ background: transparent;
        border: none; box-shadow: none;
        border-radius: 0px; padding: 8px; margin-top: 8px;
        color: {p['onSurfaceVariant']}; }}
    .corner-table-settings-entry:hover {{ background: transparent;
        color: {p['onSurface']}; }}
    .corner-table-settings-entry.selected {{
        background: transparent; color: {p['onSurface']}; }}
    .corner-table-settings-pane {{ background: {p['background']};
        font-family: {font}; }}
    .corner-table-settings-pane row, .corner-table-settings-pane button,
    .corner-table-settings-pane switch, .corner-table-settings-pane combobox,
    .corner-table-settings-pane entry {{ border-radius: {r_card}; }}
    .corner-table-settings-pane .boxed-list {{
        background: {p['surfaceContainerLow']};
        border: 1px solid {border}; border-radius: {r_card};
        box-shadow: none; }}
    .corner-table-settings-pane .boxed-list > row {{
        background: transparent; border-radius: {r_card}; }}
    .corner-table-settings-pane row {{ background: transparent;
        border-radius: 0px; }}
    .corner-table-group-title {{ font-size: 11pt; font-weight: 700;
        color: {p['onSurface']}; margin: 18px 0 6px 2px; }}
    .corner-table-group-desc {{ font-size: 9pt;
        color: {p['onSurfaceVariant']}; margin: 0 0 6px 2px; }}
    /* Light-mode contrast (Balraj 2026-12-31): libadwaita dim labels
       washed out on the matugen light palette; pin text to palette
       onSurface / onSurfaceVariant at full opacity. */
    .corner-table-settings-pane label {{ color: {p['onSurface']}; }}
    .corner-table-settings-pane .dim-label,
    .corner-table-settings-pane .subtitle,
    .corner-table-settings-pane .description {{
        color: {p['onSurfaceVariant']}; opacity: 1; }}
    .corner-table-settings-pane row label.title {{
        color: {p['onSurface']}; }}
    .corner-table-settings-pane button label,
    .corner-table-settings-pane combobox label {{
        color: {p['onSurface']}; }}
    {accents}
    """.encode()

class ThemeWatcher:
    """Reloads app CSS whenever Ryoku's colors.json changes (system
    mode) or the manual pink mode flips. System is the default."""

    def __init__(self, mode="system", style="tendril"):
        self.mode = mode if mode in ("system", "pink") else "system"
        self.style = style if style in ("tendril", "lithic") else "tendril"
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.reload()
        self._monitor = None
        if os.path.isdir(os.path.dirname(COLORS_JSON)):
            f = Gio.File.new_for_path(COLORS_JSON)
            self._monitor = f.monitor_file(Gio.FileMonitorFlags.NONE, None)
            self._monitor.connect("changed", self._on_changed)

    def set_style(self, style):
        self.style = style if style in ("tendril", "lithic") else "tendril"
        self.reload()

    def set_mode(self, mode):
        self.mode = mode if mode in ("system", "pink") else "system"
        self.reload()

    def reload(self):
        self.palette = load_palette(self.mode)
        self.provider.load_from_data(css_for(self.palette, self.style))

    def _on_changed(self, *_args):
        GLib.timeout_add(150, lambda: (self.reload(), False)[1])

# Hosts that may navigate inside the app (Muse + its auth providers).
IN_APP_SUFFIXES = ("muse.ai", "gstatic.com", "googleapis.com", "google.com",
                   "facebook.com", "meta.com", "meta.ai", "instagram.com",
                   "appleid.apple.com")
# Marketing/tracking hosts: never navigate to them, never hand them to
# the system browser. muse.ai loads a Meta pixel that tries to navigate
# to fbthirdpartypixel.com on page load; treating that as an "external
# link" sprayed Chrome tabs everywhere (2026-12-27).
TRACKING_SUFFIXES = ("fbthirdpartypixel.com", "connect.facebook.net",
                     "doubleclick.net", "googlesyndication.com",
                     "google-analytics.com", "googletagmanager.com")

# Hosts where Corner Table proactively grants web-notification permission
# (see _on_load_changed). Only muse.ai itself, not auth providers.
NOTIFICATION_GRANT_HOSTS = ("muse.ai",)

def host_of(uri):
    try:
        return (GLib.Uri.parse(uri, GLib.UriFlags.NONE).get_host() or "").lower()
    except Exception:
        return ""

def _host_matches(host, suffixes):
    return any(host == s or host.endswith("." + s) for s in suffixes)

def decide_navigation(uri, link_clicked, user_gesture):
    """Return 'allow' (in-app), 'external' (system browser) or 'ignore'.

    Only an explicit user click on a link may open the system browser.
    Redirects, JS/pixel navigations and other non-click traffic to
    non-app hosts are dropped silently instead of spawning Chrome tabs.
    """
    if not uri:
        return "ignore"
    if uri.startswith(("about:", "data:", "blob:")):
        return "allow"
    host = host_of(uri)
    if _host_matches(host, TRACKING_SUFFIXES):
        return "ignore"
    if uri.startswith(("http://", "https://")):
        if _host_matches(host, IN_APP_SUFFIXES) or ".google." in host:
            return "allow"
        return "external" if (link_clicked and user_gesture) else "ignore"
    if uri.startswith(("mailto:", "tel:")):
        return "external" if link_clicked else "ignore"
    return "ignore"

# --- Attention badges / notification decisions (pure, unit-tested) ------
#
# muse.ai has not been shown to expose an unread count in its document
# title or favicon (observed titles are chat titles like "Chat — <name>"),
# so there is deliberately NO title-based badging: ordinary title changes
# must never badge. Web notifications alone proved inert live
# (2026-12-27: two proactive Maya messages landed, no badge/popup —
# muse.ai does not fire the Notification API for them in a webview), so
# the real trigger is DOM observation (DOM_OBSERVER_JS below): muse.ai
# marks transcript messages as [data-message-item][data-message-id]
# [data-message-role="assistant"|"user"] inside a [role="log"] chat
# region, with [data-testid="hatch-composer-stop-button"] present while
# streaming. The observer watches for new assistant message ids appended
# after the previous tail and reports once per settled burst. The web
# notification path stays as a harmless second trigger; AttentionState
# dedupes bursts so both firing together counts once.

def notification_decision(mid, current, window_active, window_mapped):
    """Return (badge, desktop) for a web notification from Muse `mid`.

    Looking straight at that Muse (current pane, window focused and
    mapped) -> neither: he already sees it. A non-current Muse ->
    badge + desktop popup. The current Muse while the window is
    hidden/unfocused -> desktop popup only (no badge to clear later,
    he is already on that pane when he returns).
    """
    if mid == current and window_active and window_mapped:
        return (False, False)
    if mid != current:
        return (True, True)
    return (False, True)

# One alert per burst: a streaming reply can append several assistant
# message nodes (tool cards, follow-ups) and the web-notification path
# could in principle fire for the same burst. Events for the same Muse
# within this window of the last actual alert merge into it.
BURST_DEDUPE_SECONDS = 15.0

class AttentionState:
    """Per-Muse unseen-notification counts. Roster-agnostic: any id
    from muses.json works, nothing hardcoded."""

    def __init__(self):
        self.counts = {}
        self._last_alert = {}

    def notify(self, mid, current, window_active, window_mapped, now=None):
        badge, desktop = notification_decision(
            mid, current, window_active, window_mapped)
        if not (badge or desktop):
            return badge, desktop
        now = time.monotonic() if now is None else now
        if now - self._last_alert.get(mid, -BURST_DEDUPE_SECONDS) \
                < BURST_DEDUPE_SECONDS:
            return (False, False)  # same burst, already alerted
        self._last_alert[mid] = now
        if badge:
            self.counts[mid] = self.counts.get(mid, 0) + 1
        return badge, desktop

    def clear(self, mid):
        self.counts.pop(mid, None)
        self._last_alert.pop(mid, None)

    def count(self, mid):
        return self.counts.get(mid, 0)

# --- Poll/reload safeguard (Phase 2c, pure compare logic) ---------------
#
# Live-tested 2026-12-28: with all panes mapped (62aeaa4) background
# transcripts render and arm at preload, but muse.ai's live connection
# in a never-focused pane does not deliver new messages until Balraj
# visits that pane once; a cold-start retest without visiting badged
# neither. The observer therefore cannot be the only trigger. Safety
# net: every POLL_INTERVAL_SECONDS, each BACKGROUND pane is snapshot
# (assistant ids in DOM), reloaded invisibly (opacity 0), snapshot
# again after settle, and ids present after but not before — in the
# same chat/URL — are genuinely new messages that arrived while the
# connection slept. 90s bounds asleep-detection latency to ~90s+reload
# while costing one page load per background pane per cycle (staggered
# so reloads never bunch); when the connection is alive the observer
# still fires instantly and burst dedupe merges the two paths. The
# reload also revives a pane muse.ai unloaded after long idle: the
# compare baseline is the last known id set, never an empty DOM, so
# revived history cannot alert.
POLL_INTERVAL_SECONDS = 90.0
POLL_FIRST_DELAY_SECONDS = 40.0   # + per-pane stagger, after preload
POLL_STAGGER_SECONDS = 30.0
POLL_ID_CAP = 300                 # last-known ids kept per pane

def _poll_env_seconds(name, default):
    try:
        return max(0.2, float(os.environ[name]))
    except (KeyError, ValueError):
        return default

def poll_new_ids(before, after):
    """Assistant ids in `after` not in `before`, DOM order kept."""
    seen = set(before)
    return [i for i in after if i not in seen]

def poll_is_discontinuity(before, after):
    """Bulk transcript swap (chat switch / history reload), not new
    messages: many fresh ids AND most of the old transcript gone.
    A burst arriving while asleep keeps the old ids present, so it
    does not trip this."""
    fresh = poll_new_ids(before, after)
    if len(fresh) < 3 or len(before) <= 4:
        return False
    present = set(after)
    gone = sum(1 for i in before if i not in present)
    return gone > len(before) / 2

def poll_normalize_url(url):
    return (url or "").split("#", 1)[0].rstrip("/")

def poll_url_is_root(url):
    """muse.ai root: the open chat lives in SPA state, not the URL.
    Live-tested 2026-12-28: reloading such a pane in the background
    loses the transcript entirely (re-arms at 0), while a fresh load
    of the root — what preload does — renders the main chat. So root
    panes refresh by re-loading the root, never by reload."""
    rest = poll_normalize_url(url).split("://", 1)[-1]
    return "/" not in rest

# Snapshot of one pane's transcript identity, evaluated natively.
# Returns a JSON string; anything else is treated as a failed cycle.
POLL_SNAPSHOT_JS = r"""
(function () {
  try {
    var els = Array.prototype.slice.call(document.querySelectorAll(
      '[data-message-item][data-message-id][data-message-role="assistant"]'));
    var last = els.length ? els[els.length - 1] : null;
    return JSON.stringify({
      url: location.href,
      ids: els.map(function (e) { return e.getAttribute('data-message-id'); }),
      streaming: !!document.querySelector(
        '[data-testid="hatch-composer-stop-button"]'),
      preview: last ? (last.innerText || '').replace(/\s+/g, ' ')
        .trim().slice(0, 140) : '',
      title: document.title || '',
      body: (document.body ? document.body.innerText : '')
        .replace(/\s+/g, ' ').trim().slice(0, 160),
      thread: (document.querySelector('a[href*="/thread/"]') || {})
        .href || '',
      unread: (function () {
        var rows = document.querySelectorAll(
          '[data-testid="hatch-thread-row"]');
        if (!rows.length) return null;
        var out = [];
        Array.prototype.forEach.call(rows, function (r) {
          var t = (r.innerText || '').replace(/\s+/g, ' ').trim();
          if (t.indexOf('Unread updates') < 0) return;
          var span = r.querySelector('span[title]');
          out.push(span ? span.getAttribute('title')
                        : t.replace('Unread updates', '').trim());
        });
        return out;
      })()});
  } catch (e) { return ''; }
})()
"""

# Injected into every pane as a WebKit UserScript (top frame, document
# end; survives SPA navigation, re-injected on full reloads — chosen
# over evaluate_javascript-on-load-finished, which would need manual
# re-arming and races the SPA). Posts JSON strings to the
# "cornerTableAttention" script message handler. Everything is wrapped in
# try/catch: a muse.ai markup change must fail silently (badges stop,
# pane unaffected), never spam. __ALLOW_ANY_HOST__ is only true under
# CORNER_TABLE_DOM_OBSERVER_ANY_HOST=1 for the isolated fake-page tests.
DOM_OBSERVER_JS = r"""
(function () {
  try {
    if (window.__cornerTableObserver) return;
    window.__cornerTableObserver = true;
    var ALLOW_ANY = __ALLOW_ANY_HOST__;
    if (!ALLOW_ANY && !/(^|\.)muse\.ai$/.test(location.hostname)) return;
    function post(o) {
      try {
        window.webkit.messageHandlers.cornerTableAttention
          .postMessage(JSON.stringify(o));
      } catch (e) {}
    }
    var seen = new Set(), armed = false, pending = null,
        unreadSeen = null, unreadGraceUntil = 0,
        pendingTimer = null, lastId = null, lastUrl = location.href,
        baselineTimer = null;
    function items() {
      return Array.prototype.slice.call(
        document.querySelectorAll('[data-message-item][data-message-id]'));
    }
    function role(el) { return el.getAttribute('data-message-role') || ''; }
    function snapshot() {
      var it = items();
      it.forEach(function (el) { seen.add(el.getAttribute('data-message-id')); });
      lastId = it.length ? it[it.length - 1].getAttribute('data-message-id') : null;
      return it.length;
    }
    // Baseline after a settle period: history rendering on load and
    // transcript swaps on chat-switch must never badge. Arm only once
    // the message count is stable across two checks (or ~8s pass).
    function baseline(reason) {
      armed = false; pending = null;
      clearTimeout(pendingTimer); clearTimeout(baselineTimer);
      var lastCount = snapshot(), stable = 0, waited = 0;
      // Load gets a longer settle (history fetch); chat-switch
      // re-baselines arm faster so a message landing right after a
      // switch is not swallowed by the baseline window.
      var needStable = (reason === 'load') ? 2 : 1;
      (function settle() {
        try {
          var n = snapshot();
          stable = (n === lastCount) ? stable + 1 : 0;
          lastCount = n; waited += 700;
          // On load, don't arm on an empty transcript: panes stay
          // mapped now, so history renders during preload and the
          // baseline must capture it (arming at 0 then treating the
          // first render as attention badged history / swallowed the
          // real message). Genuinely empty panes arm at the cap.
          var cap = document.querySelector('[role="log"]') ? 12000 : 30000;
          var ready = (reason !== 'load' || n > 0 || waited >= cap);
          if ((stable >= needStable && ready) || waited >= cap) {
            armed = true;
            if (unreadSeen === null) {
              var ut = unreadTitles();
              if (ut !== null) unreadSeen = new Set(ut);
              unreadGraceUntil = Date.now() + 20000;
            }
            var it = items();
            post({type: 'dom-ready', reason: reason, url: location.href,
                  ids: it.filter(function (e) { return role(e) === 'assistant'; })
                    .map(function (e) { return e.getAttribute('data-message-id'); }),
                  assistant: it.filter(function (e) { return role(e) === 'assistant'; }).length,
                  user: it.filter(function (e) { return role(e) === 'user'; }).length,
                  rows: document.querySelectorAll('[data-testid="hatch-thread-row"]').length,
                  unread: unreadTitles(),
                  log: !!document.querySelector('[role="log"]')});
            return;
          }
          baselineTimer = setTimeout(settle, 700);
        } catch (e) {}
      })();
    }
    // One report per burst: wait until the new message's text is
    // stable ~1.2s and streaming has stopped (30s cap), so token
    // streaming never multi-counts.
    function scheduleReport(el) {
      // Already-complete message (the proactive case): report at once.
      // Hidden panes can have throttled timers, so don't make the
      // common case wait on setTimeout. Streaming replies (stop
      // button present, or empty placeholder) take the settle path.
      try {
        var t0 = (el.innerText || '').replace(/\s+/g, ' ').trim();
        if (t0 && !document.querySelector(
              '[data-testid="hatch-composer-stop-button"]')) {
          post({type: 'assistant-message', preview: t0.slice(0, 140),
                id: el.getAttribute('data-message-id'), url: location.href});
          return;
        }
      } catch (e) {}
      pending = el;
      clearTimeout(pendingTimer);
      var lastText = null, stable = 0, waited = 0;
      (function check() {
        try {
          var t = pending ? (pending.innerText || '') : '';
          var streaming = !!document.querySelector(
            '[data-testid="hatch-composer-stop-button"]');
          stable = (t === lastText && !streaming) ? stable + 1 : 0;
          lastText = t; waited += 400;
          if (stable >= 3 || waited >= 30000) {
            var preview = t.replace(/\s+/g, ' ').trim().slice(0, 140);
            var pid = pending ? pending.getAttribute('data-message-id') : null;
            pending = null;
            post({type: 'assistant-message', preview: preview,
                  id: pid, url: location.href});
            return;
          }
          pendingTimer = setTimeout(check, 400);
        } catch (e) {}
      })();
    }
    function unreadTitles() {
      var rows = document.querySelectorAll(
        '[data-testid="hatch-thread-row"]');
      if (!rows.length) return null;
      var out = [];
      Array.prototype.forEach.call(rows, function (r) {
        var t = (r.innerText || '').replace(/\s+/g, ' ').trim();
        if (t.indexOf('Unread updates') < 0) return;
        var span = r.querySelector('span[title]');
        out.push(span ? span.getAttribute('title')
                      : t.replace('Unread updates', '').trim());
      });
      return out;
    }
    function scanUnread() {
      try {
        var titles = unreadTitles();
        if (titles === null) return;
        if (unreadSeen === null || Date.now() < unreadGraceUntil) {
          // Baseline + grace: unread rows can render after the
          // transcript baseline; pre-existing unread never alerts.
          unreadSeen = new Set(titles); return;
        }
        titles.forEach(function (title) {
          if (!unreadSeen.has(title))
            post({type: 'thread-unread', title: title,
                  url: location.href});
        });
        unreadSeen = new Set(titles);
      } catch (e) {}
    }
    function scan() {
      try {
        if (location.href !== lastUrl) {
          lastUrl = location.href; baseline('url-change'); return;
        }
        var it = items();
        if (!armed) { snapshot(); return; }
        scanUnread();
        if (!it.length) return;
        var fresh = it.filter(function (el) {
          return !seen.has(el.getAttribute('data-message-id'));
        });
        if (!fresh.length) return;
        // Transcript discontinuity = chat switch (URL often does not
        // change between chats) or a history reload: re-baseline.
        var present = new Set(it.map(function (e) {
          return e.getAttribute('data-message-id');
        }));
        var gone = 0;
        seen.forEach(function (id) { if (!present.has(id)) gone++; });
        if (fresh.length >= 3 || (seen.size > 4 && gone > seen.size / 2)) {
          // Discontinuity = chat switch or late history render:
          // re-baseline silently. (Panes stay mapped now, so history
          // renders at preload and is captured by the load baseline;
          // a bulk render is never a new message.)
          baseline('discontinuity');
          return;
        }
        var lastEl = lastId ? document.querySelector(
          '[data-message-id="' + CSS.escape(lastId) + '"]') : null;
        fresh.forEach(function (el) {
          seen.add(el.getAttribute('data-message-id'));
          if (role(el) !== 'assistant') return;  // own-message echo
          // Only messages appended after the previous tail count;
          // older history prepended on scroll-up is baselined silently.
          if (lastEl && el !== lastEl &&
              !(lastEl.compareDocumentPosition(el) &
                Node.DOCUMENT_POSITION_FOLLOWING)) return;
          scheduleReport(el);
        });
        lastId = it[it.length - 1].getAttribute('data-message-id');
      } catch (e) {}
    }
    function start() {
      try {
        new MutationObserver(scan).observe(document.documentElement,
          {childList: true, subtree: true});
        baseline('load');
        setInterval(scan, 1000);  // belt-and-braces if mutations batch oddly
      } catch (e) {}
    }
    if (document.readyState === 'loading')
      document.addEventListener('DOMContentLoaded', start);
    else start();
  } catch (e) {}
})();
"""

FOCUS_SPOOF_JS = r"""
(function () {
  try {
    Object.defineProperty(document, 'hasFocus',
      {value: function () { return true; }});
    Object.defineProperty(document, 'visibilityState',
      {get: function () { return 'visible'; }});
    Object.defineProperty(document, 'hidden',
      {get: function () { return false; }});
  } catch (e) {}
})();
"""


def _hex_rgba(value):
    value = (value or "#000000").lstrip("#")
    try:
        return tuple(int(value[i:i+2], 16) / 255 for i in (0, 2, 4)) + (1.0,)
    except Exception:
        return (0, 0, 0, 1.0)


class ChamferBox(Gtk.Box):
    """Tendril cut corners, drawn with Cairo (RyoPulse ChamferBox
    approach): GTK CSS cannot clip corners, so the panel background
    is a chamfered polygon with highlighted cut edges. cut=0 is
    lithic square. Children snapshot on top."""

    def __init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=0):
        super().__init__(orientation=orientation, spacing=spacing)
        self.cut = 14
        self.fill = (0, 0, 0, 0)
        self.border = (0, 0, 0, 0)
        self.edge = None

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        if w > 0 and h > 0:
            c = max(0, min(self.cut, w // 2, h // 2))
            rect = Graphene.Rect().init(0, 0, w, h)
            cr = snapshot.append_cairo(rect)
            pts = [(c, 0), (w - c, 0), (w, c), (w, h - c),
                   (w - c, h), (c, h), (0, h - c), (0, c)]
            cr.move_to(*pts[0])
            for pt in pts[1:]:
                cr.line_to(*pt)
            cr.close_path()
            cr.set_source_rgba(*self.fill); cr.fill_preserve()
            cr.set_source_rgba(*self.border); cr.set_line_width(1)
            cr.stroke()
            if c and self.edge:
                # Highlighted cut edges (tendril signature).
                cr.set_source_rgba(*self.edge); cr.set_line_width(1.5)
                for a, b in ((pts[7], pts[0]), (pts[1], pts[2]),
                             (pts[3], pts[4]), (pts[5], pts[6])):
                    cr.move_to(*a); cr.line_to(*b); cr.stroke()
        child = self.get_first_child()
        while child is not None:
            self.snapshot_child(child, snapshot)
            child = child.get_next_sibling()


class PaneStack(Gtk.Widget):
    """All Muse panes mapped full-size, stacked opaque.

    Gtk.Stack unmaps hidden children (muse.ai then never renders
    background panes — badges died). Gtk.Overlay + opacity-0
    background panes kept them mapped but ghosted: hover redraws
    showed the pane duplicated offset, jerking front/back
    (Balraj's recording 2026-12-28) — transparency compositing /
    damage tracking with WebKitGTK surfaces at fractional scale.
    Gtk.Overlay also has no reorder API, so this container draws
    background panes first and the current pane last, all opacity
    1: the current pane is opaque, nothing shows through, and
    background panes stay mapped/rendering underneath.
    Allocation is always the full container for every pane, so
    geometry never oscillates on hover/badge/tooltip.
    """

    def __init__(self):
        super().__init__()
        self._panes = []
        self._top = None
        self.set_hexpand(True); self.set_vexpand(True)

    def add_pane(self, view):
        view.set_parent(self)
        self._panes.append(view)
        self.queue_resize()

    def remove_pane(self, view):
        if view in self._panes:
            self._panes.remove(view)
        if self._top is view:
            self._top = None
        if view.get_parent() is self:
            view.unparent()
        self.queue_resize()

    def raise_pane(self, view):
        self._top = view
        self.queue_draw()

    def draw_order(self):
        return [v for v in self._panes if v is not self._top] + \
            ([self._top] if self._top in self._panes else [])

    def do_measure(self, orientation, for_size):
        # Like the old overlay's placeholder main child: no natural
        # size of our own; hexpand/vexpand take the split remainder.
        return (0, 0, -1, -1)

    def do_size_allocate(self, width, height, baseline):
        for view in self._panes:
            view.allocate(width, height, baseline, None)

    def do_snapshot(self, snapshot):
        for view in self.draw_order():
            self.snapshot_child(view, snapshot)

    def do_dispose(self):
        for view in list(self._panes):
            self.remove_pane(view)
        Gtk.Widget.do_dispose(self)


class CornerTable(Adw.Application):
    def __init__(self):
        # Unique app: a second launch presents the existing window
        # instead of spawning a duplicate sharing the cookie jars.
        super().__init__(application_id=APP_ID)
        self.views = {}; self.current = None; self._preload_queue = []
        self.showing_settings = False; self._settings_pane = None
        self._chamfers = []
        self.attention = AttentionState(); self.badges = {}
        # Poll/reload safeguard state per Muse: last known assistant
        # ids + chat URL (in memory only), cycle generation (bumped
        # when Balraj switches to the pane, cancelling its cycle).
        self._poll = {}
        self._base_tooltips = {}
        self.muses = load_roster()
        self.state = self._load_state()
        saved = self.state.get("settings") or {}
        self.settings = {**SETTINGS_DEFAULTS,
                         **{k: bool(v) for k, v in saved.items()
                            if k in SETTINGS_DEFAULTS}}
        self.collapsed = bool(self.state.get("collapsed", False))
        self.style_mode = (self.state.get("style")
                           if self.state.get("style") in ("tendril", "lithic")
                           else "tendril")
        self.theme_mode = (self.state.get("theme")
                           if self.state.get("theme") in ("system", "pink")
                           else "system")
        self._save_timer = None

    def _load_state(self):
        try:
            with open(STATE) as f:
                state = json.load(f)
            return state if isinstance(state, dict) else {}
        except Exception:
            return {}

    def save_state(self):
        if not hasattr(self, "win"):
            return
        if self.current:
            self.state["last"] = self.current
        self.state["collapsed"] = bool(getattr(self, "collapsed", False))
        self.state["theme"] = getattr(self, "theme_mode", "system")
        self.state["style"] = getattr(self, "style_mode", "tendril")
        if hasattr(self, "settings"):
            self.state["settings"] = self.settings
        self.state["maximized"] = bool(self.win.is_maximized())
        if not self.win.is_maximized():
            width, height = self.win.get_width(), self.win.get_height()
            if width > 0 and height > 0:
                self.state["width"] = width
                self.state["height"] = height
        try:
            os.makedirs(DATA, exist_ok=True)
            with open(STATE, "w") as f:
                json.dump(self.state, f)
        except Exception:
            pass

    def _save_state_soon(self, *_args):
        if self._save_timer:
            GLib.source_remove(self._save_timer)
        self._save_timer = GLib.timeout_add(
            500, lambda: (setattr(self, "_save_timer", None),
                          self.save_state(), False)[2])

    def do_activate(self):
        if hasattr(self, "win"):
            self.win.present(); return
        # Desktop-notification click target: present + switch to Muse.
        open_muse = Gio.SimpleAction.new(
            "open-muse", GLib.VariantType.new("s"))
        open_muse.connect("activate", self._on_open_muse)
        self.add_action(open_muse)
        self.theme = ThemeWatcher(self.theme_mode, self.style_mode)
        self.win = Adw.ApplicationWindow(application=self, title="Corner Table")
        self.win.add_css_class("corner-table-window")
        self.win.set_default_size(int(self.state.get("width") or 1280),
                                  int(self.state.get("height") or 820))
        if self.state.get("maximized"):
            self.win.maximize()
        self.win.connect("close-request",
                         lambda *_: (self.save_state(), False)[1])
        self.win.connect("notify::maximized", self._save_state_soon)
        self.win.connect("notify::width", self._save_state_soon)
        self.win.connect("notify::height", self._save_state_soon)

        # Sidebar is fixed-width; the webview stack is the ONLY expanding
        # child. (A hexpand label inside the sidebar once made the whole
        # sidebar share extra space and take half the window.)
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        split.set_homogeneous(False)
        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.sidebar.set_hexpand(False)
        self.sidebar.set_vexpand(True)
        self.sidebar.add_css_class("corner-table-sidebar")
        self._collapsible = []  # widgets hidden in rail mode

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        mark = Gtk.Label(label="☕"); mark.add_css_class("corner-table-title-mark")
        mark.set_tooltip_text("Corner Table — Balraj + Corner Table")
        header.append(mark)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title = Gtk.Label(label="CORNER TABLE", xalign=0)
        title.add_css_class("corner-table-title")
        subtitle = Gtk.Label(label="Balraj + Corner Table", xalign=0)
        subtitle.add_css_class("corner-table-subtitle"); subtitle.set_ellipsize(3)
        title_box.append(title); title_box.append(subtitle)
        title_box.set_hexpand(True)
        header.append(title_box)
        self._collapsible.append(title_box)
        # Collapse lives at the top by the title (Balraj 2026-12-31);
        # no small theme/settings buttons anywhere in the sidebar.
        self.collapse_btn = Gtk.Button(label="⇤")
        self.collapse_btn.add_css_class("corner-table-tool")
        self.collapse_btn.set_valign(Gtk.Align.START)
        self.collapse_btn.set_tooltip_text("Collapse sidebar (Ctrl+B)")
        self.collapse_btn.connect(
            "clicked", lambda *_: self.set_collapsed(not self.collapsed))
        header.append(self.collapse_btn)
        self.sidebar.append(header)

        section = Gtk.Label(xalign=0)
        section.set_markup('<span>01</span> · STAFF')
        section.add_css_class("corner-table-section")
        self.sidebar.append(section)
        self._collapsible.append(section)
        rule = Gtk.Box(); rule.add_css_class("corner-table-rule")
        self.sidebar.append(rule)
        self._collapsible.append(rule)

        self.buttons = {}; self.badges = {}
        self.muse_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.sidebar.append(self.muse_list)
        self._build_muse_buttons()
        add_btn = Gtk.Button(label="+  Add Muse")
        add_btn.add_css_class("corner-table-add")
        add_btn.set_tooltip_text("Add a Muse (new isolated session)")
        add_btn.connect("clicked", lambda *_: self.add_muse_dialog())
        add_wrap = ChamferBox(); add_wrap.append(add_btn)
        self._chamfer(add_wrap, fill=None, accent="primary")
        self.sidebar.append(add_wrap)
        self._add_btn = add_btn

        spacer = Gtk.Box(); spacer.set_vexpand(True)
        self.sidebar.append(spacer)

        # RyoPulse-style profile card + tools (collapse / pink theme).
        card = ChamferBox(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        card.add_css_class("corner-table-card")
        heart = Gtk.Label(label="♥")
        heart.add_css_class("corner-table-avatar-small")
        heart.set_valign(Gtk.Align.CENTER)
        card.append(heart)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        names.set_hexpand(True)
        pname = Gtk.Label(label="Staff room", xalign=0)
        pname.add_css_class("corner-table-profile-name"); pname.set_ellipsize(3)
        psub = Gtk.Label(label="● Mod+S toggle", xalign=0)
        psub.add_css_class("corner-table-profile-sub"); psub.set_ellipsize(3)
        names.append(pname); names.append(psub)
        card.append(names)
        self._collapsible.append(names)
        self._chamfer(card, accent="primary")
        self.sidebar.append(card)

        last_key = min(len(self.muses), 9)
        hint_text = (f"Ctrl+1–{last_key} switch · Ctrl+Tab\n"
                     "Ctrl+B sidebar · Mod+S"
                     if last_key > 1 else "Ctrl+B sidebar · Mod+S")
        hint = Gtk.Label(label=hint_text, xalign=0)
        hint.add_css_class("corner-table-hint"); hint.set_ellipsize(3)
        hint.set_margin_top(8)
        self.sidebar.append(hint)
        self._collapsible.append(hint)
        self.settings_entry = Gtk.Button(label="⚙  Settings")
        self.settings_entry.add_css_class("corner-table-settings-entry")
        self.settings_entry.set_tooltip_text("Settings (Ctrl+,)")
        self.settings_entry.connect("clicked",
                                    lambda *_: self.open_settings())
        entry_wrap = ChamferBox(); entry_wrap.append(self.settings_entry)
        self._chamfer(entry_wrap, accent="primary")
        self.sidebar.append(entry_wrap)

        # Cap the sidebar allocation exactly: size_request is only a
        # minimum and content natural width would otherwise win.
        self.sidebar_scroller = Gtk.ScrolledWindow()
        self.sidebar_scroller.set_policy(Gtk.PolicyType.NEVER,
                                         Gtk.PolicyType.AUTOMATIC)
        self.sidebar_scroller.set_propagate_natural_width(False)
        self.sidebar_scroller.set_hexpand(False)
        self.sidebar_scroller.set_child(self.sidebar)
        split.append(self.sidebar_scroller)
        # All panes stay MAPPED, stacked opaque, current on top
        # (see PaneStack). Gtk.Stack unmaps non-visible children,
        # and muse.ai then never renders a background pane's
        # transcript or applies live updates to it — the DOM observer
        # saw 0 messages until Balraj switched there, whereupon
        # suppression killed the badge (live-tested 2026-12-28).
        self.pane_overlay = PaneStack()
        split.append(self.pane_overlay)
        self.win.set_content(split)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key); self.win.add_controller(keys)
        self._apply_collapsed()
        self._apply_theme_button()
        last = self.state.get("last") or self.muses[0]["id"]
        if last not in self.buttons:
            last = self.muses[0]["id"]
        self.switch(last); self.win.present()
        # Preload the other Muses in the background, staggered so the
        # first pane paints first. Lazy-creating a webview on first
        # switch made that switch feel slow (Balraj, 2026-12-27);
        # with every view warm, switching is instant.
        self._preload_queue = [m["id"] for m in self.muses if m["id"] != last]
        if self._preload_queue:
            GLib.timeout_add(600, self._preload_next)

    def _apply_collapsed(self):
        width = SIDEBAR_COLLAPSED if self.collapsed else SIDEBAR_EXPANDED
        self.sidebar.set_size_request(width, -1)
        # Clear min first: expanding 60 -> 200 otherwise sets
        # min > current max and Gtk-CRITICALs (seen live 2026-12-28).
        self.sidebar_scroller.set_min_content_width(-1)
        self.sidebar_scroller.set_max_content_width(width)
        self.sidebar_scroller.set_min_content_width(width)
        self.sidebar.set_hexpand(False)
        if self.collapsed:
            self.sidebar.add_css_class("collapsed")
        else:
            self.sidebar.remove_css_class("collapsed")
        for widget in self._collapsible:
            widget.set_visible(not self.collapsed)
        self.collapse_btn.set_label("⇥" if self.collapsed else "⇤")
        self.collapse_btn.set_tooltip_text(
            "Expand sidebar (Ctrl+B)" if self.collapsed
            else "Collapse sidebar (Ctrl+B)")
        if hasattr(self, "_add_btn"):
            self._add_btn.set_label("+" if self.collapsed else "+  Add Muse")
        if hasattr(self, "settings_entry"):
            self.settings_entry.set_label(
                "⚙" if self.collapsed else "⚙  Settings")

    def set_collapsed(self, collapsed):
        self.collapsed = bool(collapsed)
        self._apply_collapsed()
        if hasattr(self, "muse_list"):
            self._build_muse_buttons()
        self.save_state()

    def _apply_theme_button(self):
        pass  # theme lives in Settings now; no sidebar button

    def toggle_theme(self):
        self.theme_mode = "pink" if self.theme_mode == "system" else "system"
        self.theme.set_mode(self.theme_mode)
        self._apply_theme_button(); self._apply_chamfers()
        self.save_state()

    def _set_setting(self, key, value):
        self.settings[key] = bool(value)
        self.save_state()
        if key == "smooth_scrolling":
            for view in self.views.values():
                view.get_settings().set_enable_smooth_scrolling(
                    bool(value))
        if key == "badges" and not value:
            for mid in list(self.badges):
                self.attention.clear(mid)
                self._refresh_badge(mid)

    def _chamfer(self, box, fill="surfaceContainerLow",
                 border=None, accent=None, muse_id=None):
        entry = {"box": box, "fill": fill, "border": border,
                 "accent": accent, "muse_id": muse_id, "hover": False}
        self._chamfers.append(entry)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: (entry.update(hover=True),
                                            self._apply_chamfers()))
        motion.connect("leave", lambda *_: (entry.update(hover=False),
                                            self._apply_chamfers()))
        box.add_controller(motion)
        self._apply_chamfers()
        return box

    def _apply_chamfers(self):
        if not hasattr(self, "_chamfers"):
            return
        palette = load_palette(getattr(self, "theme_mode", "system"))
        lithic = getattr(self, "style_mode", "tendril") == "lithic"
        alive = []
        for e in self._chamfers:
            box = e["box"]
            if box.get_parent() is None and box is not getattr(
                    self, "_settings_pane", None):
                # Keep unparented during construction; prune only
                # boxes explicitly marked dead.
                if e.get("dead"):
                    continue
            alive.append(e)
            fill = e["fill"]
            border = e["border"] or ("outline" if lithic
                                     else "outlineVariant")
            if e["muse_id"]:
                if e["muse_id"] == self.current and not self.showing_settings:
                    fill = "surfaceContainerHigh"
                    border = e["accent"] or border
                elif self.attention.count(e["muse_id"]):
                    border = e["accent"] or border
            if e["hover"] and e["accent"]:
                border = e["accent"]
                if fill == "surfaceContainerLow":
                    fill = "surfaceContainer"
            box.cut = 0 if lithic else 14
            box.fill = _hex_rgba(palette.get(fill)) if fill else (0, 0, 0, 0)
            box.border = _hex_rgba(palette.get(border))
            box.edge = (_hex_rgba(palette.get(e["accent"] or "primary"))
                        if not lithic else None)
            box.queue_draw()
        self._chamfers = alive

    def _build_muse_buttons(self):
        for e in self._chamfers:
            if e["muse_id"]:
                e["dead"] = True
        child = self.muse_list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.muse_list.remove(child)
            child = nxt
        self.buttons = {}; self.badges = {}
        # Collapsible widgets inside cards are rebuilt; drop stale refs
        # by rebuilding that list segment is complex, so card internals
        # check collapsed state directly at build time and via CSS.
        for i, m in enumerate(self.muses):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            b = Gtk.Button(); b.set_hexpand(True)
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            avatar = self._avatar(m)
            avatar.set_halign(Gtk.Align.CENTER)
            overlay = Gtk.Overlay(); overlay.set_child(avatar)
            badge = Gtk.Label(label="")
            badge.add_css_class("corner-table-badge")
            badge.set_halign(Gtk.Align.END); badge.set_valign(Gtk.Align.START)
            badge.set_visible(False)
            overlay.add_overlay(badge)
            self.badges[m["id"]] = badge
            box.append(overlay)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            vb.set_hexpand(True)
            n = Gtk.Label(label=m["name"], xalign=0)
            n.add_css_class("corner-table-name"); n.set_ellipsize(3)
            vb.append(n)
            if m["role"]:
                r = Gtk.Label(label=m["role"], xalign=0)
                r.add_css_class("corner-table-role"); r.set_ellipsize(3)
                vb.append(r)
            vb.set_visible(not self.collapsed)
            box.append(vb)
            b.set_child(box)
            b.add_css_class("corner-table-muse")
            b.add_css_class(f"corner-table-accent-{m['accent']}")
            tip = m["name"] + (f" — {m['role']}" if m["role"] else "")
            if i < 9:
                tip += f"  (Ctrl+{i + 1})"
            b.set_tooltip_text(tip)
            self._base_tooltips[m["id"]] = tip
            b.connect("clicked", lambda _b, mid=m["id"]: self.switch(mid))
            if m["id"] == self.current and not self.showing_settings:
                b.add_css_class("selected")
            self.buttons[m["id"]] = b
            # No remove cross on sidebar cards (Balraj 2026-12-31:
            # accidental click risk); add/remove lives in Settings.
            if i < 9:
                key = Gtk.Label(label=f"^{i + 1}")
                key.add_css_class("corner-table-key")
                key.set_valign(Gtk.Align.CENTER)
                key.set_visible(not self.collapsed)
                box.append(key)
            wrap = ChamferBox()
            wrap.append(b)
            self._chamfer(wrap, accent=m["accent"], muse_id=m["id"])
            row.append(wrap)
            self.muse_list.append(row)
            self._refresh_badge(m["id"])

    def _save_roster(self):
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(ROSTER_FILE, "w") as f:
                json.dump(self.muses, f, indent=2, ensure_ascii=False)
                f.write("\n")
        except Exception as e:
            print(f"corner-table: roster save failed {e!r}", file=sys.stderr)

    def add_muse_dialog(self):
        dlg = Adw.AlertDialog(
            heading="Add a Muse",
            body="Creates a roster entry with its own isolated session. "
                 "Sign in on the new pane when it opens.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("add", "Add")
        dlg.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("add"); dlg.set_close_response("cancel")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        name_e = Gtk.Entry(placeholder_text="Name (e.g. Ivy)")
        role_e = Gtk.Entry(placeholder_text="Role (optional)")
        emoji_e = Gtk.Entry(placeholder_text="Emoji (optional, e.g. 🌿)")
        for e in (name_e, role_e, emoji_e):
            box.append(e)
        dlg.set_extra_child(box)
        def on_resp(_d, resp):
            if resp != "add":
                return
            name = name_e.get_text().strip()
            if not name:
                return
            base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "muse"
            mid, n = base, 2
            ids = {m["id"] for m in self.muses}
            while mid in ids:
                mid = f"{base}-{n}"; n += 1
            accents = ("primary", "tertiary", "secondary")
            self.muses.append({
                "id": mid, "name": name,
                "role": role_e.get_text().strip(),
                "emoji": emoji_e.get_text().strip() or "✦",
                "avatar": "",
                "accent": accents[len(self.muses) % 3],
                "start_url": "https://muse.ai"})
            self._save_roster(); self._build_muse_buttons()
            self._refresh_settings_roster()
            print(f"corner-table: added muse {mid}", file=sys.stderr)
            self.switch(mid)
        dlg.connect("response", on_resp)
        dlg.present(self.win)

    def remove_muse_dialog(self, mid):
        muse = next((m for m in self.muses if m["id"] == mid), None)
        if muse is None:
            return
        if len(self.muses) <= 1:
            dlg = Adw.AlertDialog(
                heading="Keep at least one Muse",
                body="The last Muse on the roster can't be removed.")
            dlg.add_response("ok", "OK"); dlg.present(self.win); return
        dlg = Adw.AlertDialog(
            heading=f"Remove {muse['name']}?",
            body="Removed from the roster and sidebar. Session data "
                 "(sign-in) stays on disk, so re-adding restores it.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("remove", "Remove")
        dlg.set_response_appearance("remove",
                                    Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")
        def on_resp(_d, resp):
            if resp == "remove":
                self._remove_muse(mid)
        dlg.connect("response", on_resp)
        dlg.present(self.win)

    def _remove_muse(self, mid):
        self.muses = [m for m in self.muses if m["id"] != mid]
        self._save_roster()
        view = self.views.pop(mid, None)
        if view is not None:
            try:
                view.stop_loading()
                self.pane_overlay.remove_pane(view)
                view.terminate_web_process()
            except Exception:
                pass
        self._poll.pop(mid, None)
        self.attention.clear(mid)
        self.withdraw_notification(f"corner-table-{mid}")
        print(f"corner-table: removed muse {mid} (data kept)",
              file=sys.stderr)
        self._build_muse_buttons(); self._refresh_settings_roster()
        if self.current == mid or self.current not in self.buttons:
            self.switch(self.muses[0]["id"])

    def _refresh_settings_roster(self):
        group = getattr(self, "_settings_roster_group", None)
        if group is None:
            return
        for row in getattr(self, "_settings_roster_rows", []):
            group.remove(row)
        self._settings_roster_rows = []
        for m in self.muses:
            row = Adw.ActionRow(
                title=f"{m['emoji']}  {m['name']}",
                subtitle=m["role"] or m["id"])
            rm = Gtk.Button(label="×", valign=Gtk.Align.CENTER)
            rm.add_css_class("corner-table-close")
            rm.set_tooltip_text(f"Remove {m['name']}")
            rm.connect("clicked",
                       lambda _b, mid=m["id"]: self.remove_muse_dialog(mid))
            row.add_suffix(rm)
            group.append(row); self._settings_roster_rows.append(row)

    def open_settings(self):
        # Settings is a pane like the Muse panes (Balraj 2026-12-31),
        # not a popup: it lives in the PaneStack and is raised on top.
        if self._settings_pane is None:
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER,
                                Gtk.PolicyType.AUTOMATIC)
            page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            page_box.set_margin_top(24); page_box.set_margin_bottom(24)
            page_box.set_margin_start(36); page_box.set_margin_end(36)
            scroller.set_child(page_box)
            page = scroller
            page.add_css_class("corner-table-settings-pane")

            def group(title, description=""):
                outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                t = Gtk.Label(label=title, xalign=0)
                t.add_css_class("corner-table-group-title")
                outer.append(t)
                if description:
                    d = Gtk.Label(label=description, xalign=0)
                    d.add_css_class("corner-table-group-desc")
                    d.set_wrap(True); outer.append(d)
                panel = ChamferBox()
                self._chamfer(panel, accent="primary")
                outer.append(panel)
                page_box.append(outer)
                return panel
            appearance = group("Appearance")
            theme_row = Adw.ComboRow(
                title="Theme",
                subtitle="System follows matugen; pink is manual")
            theme_row.set_model(Gtk.StringList.new(
                ["System (matugen)", "Pink"]))
            theme_row.set_selected(1 if self.theme_mode == "pink" else 0)
            theme_row.connect(
                "notify::selected",
                lambda row, _p: self._settings_theme(row.get_selected()))
            appearance.append(theme_row)
            style_row = Adw.ComboRow(
                title="Style",
                subtitle="Tendril chamfered, or lithic square/mono (RyoPulse)")
            style_row.set_model(Gtk.StringList.new(["Tendril", "Lithic"]))
            style_row.set_selected(1 if self.style_mode == "lithic" else 0)
            style_row.connect(
                "notify::selected",
                lambda row, _p: self._settings_style(row.get_selected()))
            appearance.append(style_row)
            alerts = group("Alerts")
            for key, title, subtitle in (
                    ("badges", "Sidebar badges",
                     "Count pill on a Muse's card"),
                    ("popups", "Desktop popups",
                     "Notification when a Muse messages")):
                row = Adw.SwitchRow(title=title, subtitle=subtitle,
                                    active=self.settings[key])
                row.connect("notify::active",
                            lambda r, _p, k=key:
                            self._set_setting(k, r.get_active()))
                alerts.append(row)
            rendering = group("Rendering",
                              "Compositing and DMA-BUF apply on next launch")
            for key, title, subtitle in (
                    ("compositing", "WebKit compositing mode",
                     "Off fixes garbled streaming text (next launch)"),
                    ("dmabuf", "DMA-BUF renderer",
                     "On is faster; off is software compositing "
                     "(next launch)"),
                    ("smooth_scrolling", "Smooth scrolling",
                     "Applies immediately")):
                row = Adw.SwitchRow(title=title, subtitle=subtitle,
                                    active=self.settings[key])
                row.connect("notify::active",
                            lambda r, _p, k=key:
                            self._set_setting(k, r.get_active()))
                rendering.append(row)
            files = group("Files")
            dl = Adw.ActionRow(title="Downloads folder",
                               subtitle=DOWNLOAD_DIR)
            open_btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
            open_btn.connect(
                "clicked",
                lambda *_: Gio.AppInfo.launch_default_for_uri(
                    "file://" + DOWNLOAD_DIR, None))
            dl.add_suffix(open_btn); files.append(dl)
            roster = group("Staff",
                           "Add or remove Muses; removing keeps the "
                           "session data on disk")
            self._settings_roster_group = roster
            self._settings_roster_rows = []
            self._refresh_settings_roster()
            add_row = Adw.ActionRow(title="Add a Muse",
                                    subtitle="New isolated session + sign-in")
            add_btn = Gtk.Button(label="+ Add", valign=Gtk.Align.CENTER)
            add_btn.connect("clicked",
                            lambda *_: self.add_muse_dialog())
            add_row.add_suffix(add_btn); roster.append(add_row)
            self._settings_pane = page
            page.set_hexpand(True); page.set_vexpand(True)
            self.pane_overlay.add_pane(page)
        self.showing_settings = True
        for v in self.views.values():
            v.set_can_target(False); v.set_can_focus(False)
        self._settings_pane.set_can_target(True)
        self._settings_pane.set_can_focus(True)
        self.pane_overlay.raise_pane(self._settings_pane)
        for b in self.buttons.values():
            b.remove_css_class("selected")
        self.settings_entry.add_css_class("selected")
        self.win.set_title("Corner Table — Settings")
        self._apply_chamfers()
        print("corner-table: settings pane shown", file=sys.stderr)

    def _settings_style(self, selected):
        style = "lithic" if selected == 1 else "tendril"
        if style != self.style_mode:
            self.style_mode = style
            self.theme.set_style(style)
            self._apply_chamfers(); self.save_state()

    def _settings_theme(self, selected):
        mode = "pink" if selected == 1 else "system"
        if mode != self.theme_mode:
            self.toggle_theme()

    def _avatar(self, m):
        if m["avatar"] and os.path.isfile(m["avatar"]):
            img = Gtk.Image.new_from_file(m["avatar"])
            img.set_pixel_size(30)
            img.add_css_class("corner-table-avatar-img")
            return img
        label = Gtk.Label(label=m["emoji"] or m["name"][:1].upper())
        label.add_css_class("corner-table-avatar")
        label.set_valign(Gtk.Align.CENTER)
        return label

    def make_view(self, m, session=None):
        data = os.path.join(DATA, m["id"]); cache = os.path.join(CACHE, m["id"])
        os.makedirs(data, exist_ok=True); os.makedirs(cache, exist_ok=True)
        if session is None:
            session = WebKit.NetworkSession.new(data, cache)
        # NetworkSession alone keeps cookies in memory only: without
        # persistent storage every restart is a fresh logout (found
        # 2026-12-27 after Balraj signed in and relaunched to a login
        # page). Store each Muse's cookies in its own sqlite jar.
        cookies = session.get_cookie_manager()
        cookies.set_accept_policy(WebKit.CookieAcceptPolicy.ALWAYS)
        cookies.set_persistent_storage(os.path.join(data, "cookies.sqlite"),
                                       WebKit.CookiePersistentStorage.SQLITE)
        if not getattr(session, "_corner_table_download_hooked", False):
            session._corner_table_download_hooked = True
            session.connect("download-started", self.on_download)
        view = WebKit.WebView(network_session=session)
        s = view.get_settings()
        s.set_user_agent(UA); s.set_enable_developer_extras(True)
        s.set_enable_media_stream(True); s.set_enable_webrtc(True)
        # Speed tune 2026-12-31: compositing-off fixed garbled words
        # but streaming felt slow with calm-repaint settings, so
        # smooth scrolling + canvas acceleration back on and hardware
        # acceleration always (DMA-BUF renderer stays on).
        s.set_enable_smooth_scrolling(
            self.settings.get("smooth_scrolling", True))
        s.set_enable_2d_canvas_acceleration(True)
        s.set_hardware_acceleration_policy(
            WebKit.HardwareAccelerationPolicy.ALWAYS)
        s.set_javascript_can_access_clipboard(True)
        view.connect("decide-policy", self.on_policy)
        view.connect("permission-request", lambda v, req: (req.allow(), True)[1])
        view.connect("query-permission-state", self.on_query_permission)
        view.connect("create", self.on_create)
        view.connect("load-changed",
                     lambda v, ev, mid=m["id"]: self._on_load_changed(v, ev))
        view.connect("show-notification",
                     lambda v, notif, mid=m["id"]:
                     self.on_web_notification(mid, notif))
        # DOM-observation fallback (Phase 2b): muse.ai does not fire
        # web notifications for proactive messages, so watch the
        # transcript itself. UserScript + message handler on this
        # view's own content manager; the script self-limits to
        # muse.ai hosts and fails silently on markup changes.
        ucm = view.get_user_content_manager()
        ucm.register_script_message_handler("cornerTableAttention", None)
        ucm.connect("script-message-received::cornerTableAttention",
                    lambda _ucm, value, mid=m["id"]:
                    self._on_dom_message(mid, value))
        allow_any = os.environ.get("CORNER_TABLE_DOM_OBSERVER_ANY_HOST") == "1"
        ucm.add_script(WebKit.UserScript.new(
            DOM_OBSERVER_JS.replace("__ALLOW_ANY_HOST__",
                                    "true" if allow_any else "false"),
            WebKit.UserContentInjectedFrames.TOP_FRAME,
            WebKit.UserScriptInjectionTime.END, None, None))
        # Focus spoof, document-start: muse.ai's live connection and
        # transcript rendering stay asleep in a pane that has never
        # had focus (cold-start live test 2026-12-28; even a root
        # re-load settles empty). All panes are mapped and meant to
        # be live, so tell each page it is focused/visible. The poll
        # safeguard remains as the safety net either way.
        ucm.add_script(WebKit.UserScript.new(
            FOCUS_SPOOF_JS,
            WebKit.UserContentInjectedFrames.TOP_FRAME,
            WebKit.UserScriptInjectionTime.START, None, None))
        view.load_uri(m["start_url"])
        return view

    def _verdict(self, action):
        req = action.get_request()
        uri = (req.get_uri() if req else None) or ""
        link_clicked = action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED
        return uri, decide_navigation(uri, link_clicked, action.is_user_gesture())

    def on_query_permission(self, view, query):
        # Pre-grant web notifications for Muse panes: without this,
        # Notification.permission reads "denied" (no user gesture in an
        # embedded webview) and muse.ai would never fire one. Balraj
        # asked for notifications; other permissions keep WebKit defaults.
        if query.get_name() == "notifications":
            query.finish(WebKit.PermissionState.GRANTED)
            return True
        return False

    def on_create(self, view, action):
        # New-window requests (target=_blank, window.open): same rules as
        # navigation. In-app/auth popups load in this pane; only a real
        # link click to an outside site goes to the system browser.
        uri, verdict = self._verdict(action)
        if verdict == "external":
            Gio.AppInfo.launch_default_for_uri(uri, None)
        elif verdict == "allow" and uri.startswith("http"):
            view.load_uri(uri)
        return None

    def on_policy(self, view, decision, dtype):
        if dtype in (WebKit.PolicyDecisionType.NAVIGATION_ACTION,
                     WebKit.PolicyDecisionType.NEW_WINDOW_ACTION):
            uri, verdict = self._verdict(decision.get_navigation_action())
            if verdict == "allow":
                if dtype == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION and uri.startswith("http"):
                    view.load_uri(uri); decision.ignore(); return True
                return False
            if verdict == "external":
                Gio.AppInfo.launch_default_for_uri(uri, None)
            decision.ignore(); return True
        if dtype == WebKit.PolicyDecisionType.RESPONSE:
            if not decision.is_mime_type_supported():
                decision.download(); return True
        return False

    def on_download(self, session, download):
        state = {}
        def dest(dl, suggested):
            try:
                path = download_destination(suggested)
            except OSError as e:
                print(f"corner-table: download dest failed: {e}",
                      file=sys.stderr)
                path = os.path.join(HOME, "Downloads",
                                    os.path.basename(suggested or "download"))
            state["path"] = path
            dl.set_destination(path)
        def finished(dl):
            path = state.get("path", "?")
            print(f"corner-table: download saved {path}", file=sys.stderr)
            self._download_seq = getattr(self, "_download_seq", 0) + 1
            notif = Gio.Notification.new("Download saved")
            notif.set_body(
                f"Saved to muse-corner-table/{os.path.basename(path)}")
            notif.set_icon(Gio.ThemedIcon.new(APP_ID))
            self.send_notification(
                f"corner-table-download-{self._download_seq}", notif)
        def failed(dl, error):
            print(f"corner-table: download failed {state.get('path', '?')}: "
                  f"{error.message}", file=sys.stderr)
        download.connect("decide-destination", dest)
        download.connect("finished", finished)
        download.connect("failed", failed)

    def _window_state(self):
        if not hasattr(self, "win"):
            return (False, False)
        return (bool(self.win.is_active()), bool(self.win.get_mapped()))

    def _on_load_changed(self, view, event):
        # Grant notification permission once per pane. WebKit only
        # prompts for Notification.requestPermission() during a user
        # gesture, and evaluate_javascript runs in that context; without
        # this, permission stays default/denied in an embedded webview
        # and muse.ai could never fire a notification even if it tries.
        # Balraj opted into notifications (Phase 2), so grant silently
        # for muse.ai pages only.
        if event != WebKit.LoadEvent.FINISHED:
            return
        if getattr(view, "_corner_table_notif_granted", False):
            return
        if not _host_matches(host_of(view.get_uri() or ""),
                             NOTIFICATION_GRANT_HOSTS):
            return
        view._corner_table_notif_granted = True
        view.evaluate_javascript(
            "if (window.Notification && Notification.permission === 'default')"
            " Notification.requestPermission();",
            -1, None, None, None, None)

    def on_attention_event(self, mid, title="", body=""):
        """Shared badge/desktop path for both triggers (web
        notification and DOM observation). Burst-deduped inside
        AttentionState, so both firing together alerts once."""
        active, mapped = self._window_state()
        badge, desktop = self.attention.notify(
            mid, None if self.showing_settings else self.current, active, mapped)
        if not self.settings.get("badges", True):
            badge = False
        if not self.settings.get("popups", True):
            desktop = False
        print(f"corner-table: attention {mid} badge={badge} "
              f"desktop={desktop} current={self.current}",
              file=sys.stderr)
        if badge:
            self._refresh_badge(mid)
        if desktop:
            muse = next((m for m in self.muses if m["id"] == mid), None)
            name = muse["name"] if muse else mid
            notif = Gio.Notification.new(
                f"{name} — {title}" if title and title != name else name)
            if body:
                notif.set_body(body)
            notif.set_icon(Gio.ThemedIcon.new(APP_ID))
            notif.set_default_action_and_target(
                "app.open-muse", GLib.Variant("s", mid))
            # Stable id per Muse: repeats replace, never stack.
            self.send_notification(f"corner-table-{mid}", notif)

    def on_web_notification(self, mid, web_notif):
        """Forward a muse.ai web notification. Always handled (True)
        so WebKit never shows its own duplicate."""
        self.on_attention_event(
            mid, (web_notif.get_title() or "").strip(),
            (web_notif.get_body() or "").strip())
        return True

    def _on_dom_message(self, mid, value):
        """Messages from the injected DOM observer. Payload is a JSON
        string; anything malformed is dropped silently."""
        try:
            payload = json.loads(value.to_string())
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        kind = payload.get("type")
        if kind == "assistant-message":
            # Keep the poll baseline current so a later reload-compare
            # never re-alerts a message the observer already reported.
            self._poll_note_ids(mid, payload.get("url"),
                                [payload.get("id")], append=True)
            preview = payload.get("preview")
            self.on_attention_event(
                mid, "", preview.strip() if isinstance(preview, str) else "")
        elif kind == "thread-unread":
            # Side-chat arrival: thread list gained an unread row.
            # Burst dedupe merges with a transcript-observer report
            # for the same message.
            title = payload.get("title")
            print(f"corner-table: thread-unread {mid} {title!r}",
                  file=sys.stderr)
            self.on_attention_event(
                mid, title if isinstance(title, str) else "",
                "Unread updates")
        elif kind == "dom-ready":
            self._poll_note_ids(mid, payload.get("url"),
                                payload.get("ids"))
            st = self._poll_state(mid)
            if st["unread"] is None \
                    and isinstance(payload.get("unread"), list):
                st["unread"] = [t for t in payload["unread"]
                                if isinstance(t, str)]
            # One diagnostic line per baseline so a stale-selector
            # failure is visible in the log instead of silent forever.
            print(f"corner-table: DOM observer armed for {mid} "
                  f"({payload.get('reason')}): "
                  f"{payload.get('assistant')} assistant / "
                  f"{payload.get('user')} user messages, "
                  f"{payload.get('rows')} thread rows, "
                  f"log={'yes' if payload.get('log') else 'no'} "
                  f"url={payload.get('url')}",
                  file=sys.stderr)
            if not payload.get("assistant") and not payload.get("user"):
                print(f"corner-table: WARNING no message items matched for "
                      f"{mid} — muse.ai markup may have changed; "
                      f"badges will not fire for this pane",
                      file=sys.stderr)

    # --- Poll/reload safeguard (Phase 2c) ---------------------------
    # Observer stays primary; this catches messages that arrived
    # while a background pane's live connection was asleep (never
    # focused, or unloaded after idle). See POLL_* constants above.

    def _poll_state(self, mid):
        return self._poll.setdefault(
            mid, {"ids": [], "url": "", "inflight": False, "gen": 0,
                  "unread": None})

    def _poll_note_ids(self, mid, url, ids, append=False):
        """Record last-known assistant ids for a pane. Only ever
        called with a successful snapshot; an empty DOM never wipes
        the baseline (that would alert on all revived history)."""
        if not isinstance(ids, list):
            return
        clean = [i for i in ids if isinstance(i, str) and i]
        if not clean:
            return
        st = self._poll_state(mid)
        if append and poll_normalize_url(url) == st["url"]:
            clean = st["ids"] + [i for i in clean if i not in st["ids"]]
        st["ids"] = clean[-POLL_ID_CAP:]
        if isinstance(url, str) and url:
            st["url"] = poll_normalize_url(url)

    def _poll_schedule(self, mid, delay_seconds):
        GLib.timeout_add(int(delay_seconds * 1000),
                         lambda: (self._poll_cycle(mid), False)[1])

    def _poll_finish(self, mid, outcome):
        st = self._poll_state(mid)
        st["inflight"] = False
        print(f"corner-table: poll {mid} {outcome}", file=sys.stderr)
        self._poll_schedule(mid, _poll_env_seconds(
            "CORNER_TABLE_POLL_INTERVAL_SECONDS", POLL_INTERVAL_SECONDS))

    def _poll_snapshot(self, view, callback):
        """Async transcript snapshot; callback(dict) or callback(None)
        on any failure. Never raises."""
        def done(v, result):
            try:
                snap = json.loads(
                    v.evaluate_javascript_finish(result).to_string())
                if not isinstance(snap, dict) \
                        or not isinstance(snap.get("ids"), list):
                    raise ValueError("bad snapshot")
                snap["ids"] = [i for i in snap["ids"]
                               if isinstance(i, str) and i]
                callback(snap)
            except Exception as e:
                callback({"ids": [], "error": repr(e)})
        try:
            view.evaluate_javascript(POLL_SNAPSHOT_JS, -1, None, None,
                                     None, done)
        except Exception:
            callback(None)

    def _poll_cycle(self, mid):
        st = self._poll_state(mid)
        view = self.views.get(mid)
        if view is None:
            return self._poll_finish(mid, "skipped not-loaded")
        if mid == self.current and not self.showing_settings:
            return self._poll_finish(mid, "skipped current")
        if st["inflight"]:
            return self._poll_finish(mid, "skipped inflight")
        uri = view.get_uri() or ""
        allow_any = os.environ.get(
            "CORNER_TABLE_DOM_OBSERVER_ANY_HOST") == "1"
        if not uri.startswith("http") and not allow_any:
            return self._poll_finish(mid, "skipped no-uri")
        st["inflight"] = True
        gen = st["gen"]

        def stale():
            return gen != st["gen"] or (mid == self.current and not self.showing_settings)

        def before_snap(snap):
            if stale():
                return self._poll_finish(mid, "skipped switched-to")
            if snap is None:
                return self._poll_finish(mid, "skipped snapshot-failed")
            if snap.get("streaming"):
                # Connection is clearly alive; the observer owns
                # this reply. Reloading mid-stream helps nobody.
                return self._poll_finish(mid, "skipped streaming")
            if snap["ids"]:
                before, before_url = snap["ids"], snap.get("url", "")
                self._poll_note_ids(mid, before_url, before)
            elif st["ids"]:
                # DOM empty (pane unloaded while idle): compare
                # against last known ids, never against empty.
                before, before_url = list(st["ids"]), st["url"]
            else:
                return self._poll_finish(mid, "skipped empty-no-baseline")
            # Refresh mechanism, live-tested 2026-12-28: reloading or
            # re-loading the root in an EXISTING background view
            # settles on a blank page (body empty, transcript gone),
            # while a FRESH view's first load — preload — renders
            # the main chat. So root panes refresh by building a
            # replacement view on the same session, comparing, then
            # swapping it in; the old pane is untouched until the
            # replacement proves itself. Non-root (thread URL) panes
            # reload in place, preserving the open chat.
            muse = next((m for m in self.muses if m["id"] == mid), None)
            replacement = None
            if poll_url_is_root(before_url) and muse is not None:
                try:
                    replacement = self.make_view(
                        muse, session=view.get_network_session())
                except Exception:
                    replacement = None
                if replacement is not None:
                    replacement.set_hexpand(True)
                    replacement.set_vexpand(True)
                    replacement.set_halign(Gtk.Align.FILL)
                    replacement.set_valign(Gtk.Align.FILL)
                    replacement.set_can_target(False)
                    replacement.set_can_focus(False)
                    # Opaque but drawn under the current pane.
                    self.pane_overlay.add_pane(replacement)
            if replacement is None:
                try:
                    view.reload()
                except Exception:
                    return self._poll_finish(mid, "skipped reload-failed")
            settle(before, poll_normalize_url(before_url), None, 0,
                   replacement, {})

        def discard(replacement):
            if replacement is not None:
                try:
                    if replacement.get_parent() is self.pane_overlay:
                        self.pane_overlay.remove_pane(replacement)
                    replacement.terminate_web_process()
                except Exception:
                    pass

        def settle(before, before_url, last_ids, attempts,
                   replacement, last_snap):
            target = replacement if replacement is not None else view
            if stale():
                discard(replacement)
                return self._poll_finish(mid, "skipped switched-to")
            if attempts > int(_poll_env_seconds(
                    "CORNER_TABLE_POLL_SETTLE_ATTEMPTS", 25)):
                # ~25s; back off to next interval, never loop hot.
                print(f"corner-table: poll {mid} settle diag "
                      f"title={last_snap.get('title')!r} "
                      f"thread={last_snap.get('thread')!r} "
                      f"body={last_snap.get('body')!r} "
                      f"error={last_snap.get('error')!r}",
                      file=sys.stderr)
                discard(replacement)
                return self._poll_finish(mid, "skipped settle-timeout")

            def after_snap(snap):
                if stale():
                    discard(replacement)
                    return self._poll_finish(mid, "skipped switched-to")
                ids = snap["ids"] if snap else []
                if target.is_loading() or not ids or ids != last_ids:
                    GLib.timeout_add(1000, lambda: (
                        settle(before, before_url, ids, attempts + 1,
                               replacement, snap or {}),
                        False)[1])
                    return
                compare(before, before_url, snap, replacement)
            self._poll_snapshot(target, after_snap)

        def compare(before, before_url, snap, replacement=None):
            after = snap["ids"]
            after_url = poll_normalize_url(snap.get("url", ""))
            if replacement is not None:
                # Replacement proved itself: swap it in as the pane.
                self.views[mid] = replacement
                discard(view)
            if replacement is None and before_url and after_url \
                    and after_url != before_url:
                self._poll_note_ids(mid, after_url, after)
                return self._poll_finish(mid, "rebaselined url-change")
            if poll_is_discontinuity(before, after):
                self._poll_note_ids(mid, after_url, after)
                return self._poll_finish(mid, "rebaselined discontinuity")
            new = poll_new_ids(before, after)
            self._poll_note_ids(mid, after_url, after)
            unread_after = snap.get("unread")
            new_unread = []
            if isinstance(unread_after, list):
                unread_after = [t for t in unread_after
                                if isinstance(t, str)]
                if st["unread"] is not None:
                    new_unread = [t for t in unread_after
                                  if t not in st["unread"]]
                st["unread"] = unread_after
            if new_unread and not new:
                print(f"corner-table: poll-unread {mid} "
                      f"{new_unread!r}", file=sys.stderr)
                self.on_attention_event(mid, new_unread[0],
                                        "Unread updates")
                return self._poll_finish(
                    mid, f"unread={len(new_unread)}")
            if not new:
                return self._poll_finish(mid, "unchanged")
            # Fire before finishing so the attention line precedes
            # the poll line; burst dedupe merges any observer report
            # for the same arrival.
            preview = snap.get("preview")
            self.on_attention_event(
                mid, "", preview.strip()
                if isinstance(preview, str) else "")
            self._poll_finish(mid, f"new={len(new)}")

        self._poll_snapshot(view, before_snap)

    def _on_open_muse(self, _action, param):
        mid = param.get_string() if param else ""
        if mid in self.buttons:
            self.switch(mid)
        if hasattr(self, "win"):
            self.win.present()

    def _refresh_badge(self, mid):
        if hasattr(self, "_chamfers"):
            self._apply_chamfers()
        count = self.attention.count(mid)
        badge = self.badges.get(mid)
        if badge is not None:
            badge.set_label(str(count) if count <= 9 else "9+")
            badge.set_visible(count > 0)
        button = self.buttons.get(mid)
        if button is not None:
            if count > 0:
                button.add_css_class("attention")
                button.set_tooltip_text(
                    self._base_tooltips.get(mid, mid)
                    + f"  ·  {count} waiting")
            else:
                button.remove_css_class("attention")
                button.set_tooltip_text(self._base_tooltips.get(mid, mid))

    def ensure_view(self, mid):
        if mid not in self.views:
            m = next(x for x in self.muses if x["id"] == mid)
            v = self.make_view(m); self.views[mid] = v
            v.set_hexpand(True); v.set_vexpand(True)
            v.set_halign(Gtk.Align.FILL); v.set_valign(Gtk.Align.FILL)
            # Born mapped-but-covered; switch() raises the current
            # pane. Opaque + no target/focus keeps background panes
            # rendering and receiving live updates without ever
            # showing through or eating input.
            v.set_can_target(False)
            v.set_can_focus(False)
            self.pane_overlay.add_pane(v)
            # First poll after preload settles, staggered per roster
            # position so background reloads never bunch.
            index = [m["id"] for m in self.muses].index(mid)
            self._poll_schedule(mid, _poll_env_seconds(
                "CORNER_TABLE_POLL_FIRST_DELAY_SECONDS",
                POLL_FIRST_DELAY_SECONDS)
                + index * _poll_env_seconds(
                    "CORNER_TABLE_POLL_STAGGER_SECONDS",
                    POLL_STAGGER_SECONDS))
        return self.views[mid]

    def _preload_next(self):
        while self._preload_queue:
            mid = self._preload_queue.pop(0)
            if mid not in self.views:
                self.ensure_view(mid)
                break
        if self._preload_queue:
            GLib.timeout_add(700, self._preload_next)
        return False

    def switch(self, mid):
        m = next(x for x in self.muses if x["id"] == mid)
        self.ensure_view(mid)
        # Cancel any in-flight poll cycle for this pane: he is
        # looking at it now, so its pending alert must not fire.
        # The reload itself is harmless; content settles in place.
        self._poll_state(mid)["gen"] += 1
        previous = self.current
        self.current = mid
        self.showing_settings = False
        if hasattr(self, "settings_entry"):
            self.settings_entry.remove_css_class("selected")
        if self._settings_pane is not None:
            self._settings_pane.set_can_target(False)
            self._settings_pane.set_can_focus(False)
        # He is looking at this pane: whatever is in its transcript
        # is seen, so seed the poll baseline from it (a cancelled
        # cycle must not recount messages he already read). Same for
        # the pane he is leaving, whose reload may only have settled
        # while he was on it.
        for seen_mid in {mid, previous} - {None}:
            if seen_mid in self.views:
                self._poll_snapshot(
                    self.views[seen_mid],
                    lambda snap, seen_mid=seen_mid: snap
                    and self._poll_note_ids(
                        seen_mid, snap.get("url"), snap["ids"]))
        for vid, v in self.views.items():
            active = (vid == mid)
            v.set_can_target(active); v.set_can_focus(active)
        self.pane_overlay.raise_pane(self.views[mid])
        if self.attention.count(mid):
            self.attention.clear(mid); self._refresh_badge(mid)
        self.withdraw_notification(f"corner-table-{mid}")
        for k, b in self.buttons.items():
            (b.add_css_class if k == mid else b.remove_css_class)("selected")
        self.win.set_title(f"Corner Table — {m['name']}")
        self._apply_chamfers()
        self.save_state()
        self.views[mid].grab_focus()

    def on_key(self, ctrl, keyval, keycode, state):
        if not (state & Gdk.ModifierType.CONTROL_MASK): return False
        name = Gdk.keyval_name(keyval) or ""
        if name == "comma":
            self.open_settings(); return True
        if name.lower() == "b":
            self.set_collapsed(not self.collapsed); return True
        if name.isdigit() and 1 <= int(name) <= min(len(self.muses), 9):
            self.switch(self.muses[int(name) - 1]["id"]); return True
        if name in ("Tab", "ISO_Left_Tab"):
            ids = [m["id"] for m in self.muses]
            step = -1 if state & Gdk.ModifierType.SHIFT_MASK else 1
            self.switch(ids[(ids.index(self.current) + step) % len(ids)]); return True
        return False

if __name__ == "__main__":
    sys.exit(CornerTable().run(sys.argv))

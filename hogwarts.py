#!/usr/bin/env python3
"""Hogwarts — one window for all of Balraj's Muses. Phase 0 prototype."""
import json, os, subprocess, sys
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("WebKit", "6.0")
from gi.repository import Gtk, Adw, WebKit, Gio, GLib, Gdk

APP_ID = "ai.muse.Hogwarts"
HOME = os.path.expanduser("~")
DATA = os.path.join(GLib.get_user_data_dir(), "hogwarts")
CACHE = os.path.join(GLib.get_user_cache_dir(), "hogwarts")
STATE = os.path.join(DATA, "state.json")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
MUSES = [
    {"id": "dumbledore", "name": "Dumbledore", "role": "Coordinator", "emoji": "🧙"},
    {"id": "hermoine", "name": "Hermoine", "role": "Knowledge · reading", "emoji": "📚"},
    {"id": "ronald", "name": "Ronald", "role": "Life ops", "emoji": "🧡"},
]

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

class Hogwarts(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.views = {}; self.current = None

    def do_activate(self):
        if hasattr(self, "win"):
            self.win.present(); return
        self.win = Adw.ApplicationWindow(application=self, title="Hogwarts")
        self.win.set_default_size(1280, 820)
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        side.set_size_request(210, -1)
        for cls in ("sidebar",): side.add_css_class(cls)
        title = Gtk.Label(label="🪄 Hogwarts", xalign=0)
        title.add_css_class("title-3"); title.set_margin_top(12); title.set_margin_start(12); title.set_margin_bottom(8)
        side.append(title)
        self.buttons = {}
        for i, m in enumerate(MUSES):
            b = Gtk.Button()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.append(Gtk.Label(label=m["emoji"]))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            n = Gtk.Label(label=m["name"], xalign=0); n.add_css_class("heading")
            r = Gtk.Label(label=m["role"], xalign=0); r.add_css_class("caption"); r.add_css_class("dim-label")
            vb.append(n); vb.append(r); box.append(vb); b.set_child(box)
            b.add_css_class("flat"); b.set_margin_start(8); b.set_margin_end(8)
            b.connect("clicked", lambda _b, mid=m["id"]: self.switch(mid))
            side.append(b); self.buttons[m["id"]] = b
        hint = Gtk.Label(label="Ctrl+1/2/3 switch\nCtrl+Tab cycle", xalign=0)
        hint.add_css_class("caption"); hint.add_css_class("dim-label")
        hint.set_margin_start(12); hint.set_margin_top(12); side.append(hint)
        split.append(side); split.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        self.stack = Gtk.Stack(); self.stack.set_hexpand(True); self.stack.set_vexpand(True)
        split.append(self.stack)
        self.win.set_content(split)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key); self.win.add_controller(keys)
        last = "dumbledore"
        try: last = json.load(open(STATE)).get("last", last)
        except Exception: pass
        if last not in self.buttons: last = "dumbledore"
        self.switch(last); self.win.present()

    def make_view(self, m):
        data = os.path.join(DATA, m["id"]); cache = os.path.join(CACHE, m["id"])
        os.makedirs(data, exist_ok=True); os.makedirs(cache, exist_ok=True)
        session = WebKit.NetworkSession.new(data, cache)
        # NetworkSession alone keeps cookies in memory only: without
        # persistent storage every restart is a fresh logout (found
        # 2026-12-27 after Balraj signed in and relaunched to a login
        # page). Store each Muse's cookies in its own sqlite jar.
        cookies = session.get_cookie_manager()
        cookies.set_accept_policy(WebKit.CookieAcceptPolicy.ALWAYS)
        cookies.set_persistent_storage(os.path.join(data, "cookies.sqlite"),
                                       WebKit.CookiePersistentStorage.SQLITE)
        session.connect("download-started", self.on_download)
        view = WebKit.WebView(network_session=session)
        s = view.get_settings()
        s.set_user_agent(UA); s.set_enable_developer_extras(True)
        s.set_enable_media_stream(True); s.set_enable_webrtc(True)
        s.set_javascript_can_access_clipboard(True)
        view.connect("decide-policy", self.on_policy)
        view.connect("permission-request", lambda v, req: (req.allow(), True)[1])
        view.connect("create", self.on_create)
        view.load_uri("https://muse.ai")
        return view

    def _verdict(self, action):
        req = action.get_request()
        uri = (req.get_uri() if req else None) or ""
        link_clicked = action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED
        return uri, decide_navigation(uri, link_clicked, action.is_user_gesture())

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
        def dest(dl, suggested):
            path = os.path.join(HOME, "Downloads", suggested or "download")
            dl.set_destination(path)
        download.connect("decide-destination", dest)

    def switch(self, mid):
        m = next(x for x in MUSES if x["id"] == mid)
        if mid not in self.views:
            v = self.make_view(m); self.views[mid] = v; self.stack.add_named(v, mid)
        self.stack.set_visible_child_name(mid); self.current = mid
        for k, b in self.buttons.items():
            (b.add_css_class if k == mid else b.remove_css_class)("suggested-action")
        self.win.set_title(f"Hogwarts — {m['name']}")
        os.makedirs(DATA, exist_ok=True)
        json.dump({"last": mid}, open(STATE, "w"))
        self.views[mid].grab_focus()

    def on_key(self, ctrl, keyval, keycode, state):
        if not (state & Gdk.ModifierType.CONTROL_MASK): return False
        name = Gdk.keyval_name(keyval) or ""
        if name in ("1", "2", "3"):
            self.switch(MUSES[int(name) - 1]["id"]); return True
        if name in ("Tab", "ISO_Left_Tab"):
            ids = [m["id"] for m in MUSES]
            step = -1 if state & Gdk.ModifierType.SHIFT_MASK else 1
            self.switch(ids[(ids.index(self.current) + step) % len(ids)]); return True
        return False

if __name__ == "__main__":
    sys.exit(Hogwarts().run(sys.argv))

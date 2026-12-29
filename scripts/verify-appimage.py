#!/usr/bin/env python3
"""Verify a built FireFox Air AppImage end-to-end.

Checks:
  * SHA-256 of the AppImage against its .sha256 sidecar
  * --version output
  * AppDir contents (configs, bundled uBlock Origin, pruned AI/update binaries)
  * active enterprise policies and key prefs on a fresh profile
  * uBlock Origin installed, active, managed settings and all 16 filter lists
  * an ad request is actually blocked on a local test page
  * the dedicated profile directory is used by AppRun (XDG_CONFIG_HOME test)

Usage:  python3 scripts/verify-appimage.py [path/to/FireFox-Air-*.AppImage]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_APPIMAGE = ROOT / "dist" / "FireFox-Air-162.0.2-x86_64.AppImage"
EXPECTED_FIREFOX_VERSION = "Mozilla Firefox 162.0.2"
EXPECTED_UBO_VERSION = "1.78.2"

EXPECTED_POLICIES = sorted([
    "3rdparty",
    "AIControls",
    "AutofillAddressEnabled",
    "AutofillCreditCardEnabled",
    "DisableAccounts",
    "DisableAppUpdate",
    "DisableFeedbackCommands",
    "DisableFirefoxScreenshots",
    "DisableFirefoxStudies",
    "DisableRemoteImprovements",
    "DisableTelemetry",
    "DisplayBookmarksToolbar",
    "DontCheckDefaultBrowser",
    "EnableTrackingProtection",
    "ExtensionSettings",
    "ExtensionUpdate",
    "FirefoxHome",
    "FirefoxSuggest",
    "IPProtectionAvailable",
    "NetworkPrediction",
    "NoDefaultBookmarks",
    "OverrideFirstRunPage",
    "OverridePostUpdatePage",
    "SearchBar",
    "SearchSuggestEnabled",
    "SkipTermsOfUse",
    "UserMessaging",
    "VisualSearchEnabled",
])

# name -> (expected value, must be locked)
EXPECTED_PREFS = {
    # AI / ML / Smart Window / translations / PDF alt text / speech / widgets
    "browser.ai.control.default": ("blocked", True),
    "browser.ai.control.translations": ("blocked", True),
    "browser.ai.control.pdfjsAltText": ("blocked", True),
    "browser.ai.control.smartTabGroups": ("blocked", True),
    "browser.ai.control.linkPreviewKeyPoints": ("blocked", True),
    "browser.ai.control.sidebarChatbot": ("blocked", True),
    "browser.ai.control.smartWindow": ("blocked", True),
    "browser.ai.control.speechRecognition": ("blocked", True),
    "browser.ai.control.generatedWidgets": ("blocked", True),
    "browser.ml.enable": (False, True),
    "browser.ml.chat.enabled": (False, True),
    "browser.ml.chat.page": (False, True),
    "browser.ml.linkPreview.enabled": (False, True),
    "browser.ml.linkPreview.optin": (False, True),
    "browser.ml.pageAssist.enabled": (False, False),
    "browser.ml.modelCacheMaxSize": (0, False),
    "extensions.ml.enabled": (False, False),
    "browser.translations.enable": (False, True),
    "browser.tabs.groups.smart.enabled": (False, True),
    "browser.tabs.groups.smart.userEnabled": (False, True),
    "browser.tabs.groups.smart.searchTopicEnabled": (False, False),
    "browser.smartwindow.enabled": (False, True),
    "browser.smartwindow.aitab.enabled": (False, False),
    "browser.smartwindow.agent.enabled": (False, False),
    "browser.smartwindow.autoTabGrouping.enabled": (False, False),
    "pdfjs.enableAltText": (False, True),
    "pdfjs.enableAltTextForEnglish": (False, True),
    "pdfjs.enableAltTextModelDownload": (False, True),
    "media.webspeech.recognition.enable": (False, False),
    "browser.widgets.generated.enabled": (False, False),
    # Telemetry, studies, accounts, onboarding, updates, screenshots, add-on discovery
    "app.normandy.enabled": (False, False),
    "app.shield.optoutstudies.enabled": (False, False),
    "toolkit.telemetry.unified": (False, False),
    "toolkit.telemetry.enabled": (False, True),
    "datareporting.healthreport.uploadEnabled": (False, True),
    "datareporting.policy.dataSubmissionEnabled": (False, True),
    "datareporting.usage.uploadEnabled": (False, True),
    "browser.crashReports.unsubmittedCheck.enabled": (False, False),
    "browser.tabs.crashReporting.sendReport": (False, False),
    "identity.fxaccounts.enabled": (False, True),
    "browser.aboutwelcome.enabled": (False, True),
    "screenshots.browser.component.enabled": (False, True),
    "extensions.htmlaboutaddons.recommendations.enabled": (False, True),
    "extensions.getAddons.cache.enabled": (False, False),
    "extensions.getAddons.showPane": (False, True),
    "extensions.update.enabled": (False, True),
    "extensions.pocket.enabled": (False, False),
    "browser.discovery.enabled": (False, False),
    # New tab: search only, no stories/widgets/sponsored content/telemetry
    "browser.newtabpage.activity-stream.showSearch": (True, True),
    "browser.newtabpage.activity-stream.feeds.topsites": (False, True),
    "browser.newtabpage.activity-stream.feeds.section.topstories": (False, True),
    "browser.newtabpage.activity-stream.feeds.section.highlights": (False, True),
    "browser.newtabpage.activity-stream.showSponsored": (False, True),
    "browser.newtabpage.activity-stream.showSponsoredTopSites": (False, True),
    "browser.newtabpage.activity-stream.showWeather": (False, True),
    "browser.newtabpage.activity-stream.widgets.enabled": (False, True),
    "browser.newtabpage.activity-stream.widgets.weather.enabled": (False, True),
    "browser.newtabpage.activity-stream.unifiedAds.tiles.enabled": (False, False),
    "browser.newtabpage.activity-stream.unifiedAds.spocs.enabled": (False, False),
    "browser.newtabpage.activity-stream.telemetry": (False, False),
    "browser.newtabpage.activity-stream.feeds.telemetry": (False, False),
    "browser.newtabpage.activity-stream.discoverystream.promoCard.visible": (False, False),
    "browser.newtabpage.activity-stream.discoverystream.sections.enabled": (False, False),
    # Address bar: no suggestions, Quick Suggest, trending, weather, visual search
    "browser.urlbar.quicksuggest.enabled": (False, False),
    "browser.urlbar.quicksuggest.online.enabled": (False, True),
    "browser.urlbar.quicksuggest.mlEnabled": (False, False),
    "browser.urlbar.suggest.quicksuggest.all": (False, True),
    "browser.urlbar.suggest.quicksuggest.nonsponsored": (False, True),
    "browser.urlbar.suggest.quicksuggest.sponsored": (False, True),
    "browser.urlbar.trending.featureGate": (False, False),
    "browser.urlbar.suggest.trending": (False, False),
    "browser.urlbar.weather.featureGate": (False, False),
    "browser.urlbar.suggest.weather": (False, False),
    "browser.urlbar.contextualSearch.enabled": (False, False),
    "browser.urlbar.suggest.recentsearches": (False, False),
    "browser.urlbar.suggest.searches": (False, True),
    "browser.search.suggest.enabled": (False, True),
    "browser.search.visualSearch.featureGate": (False, True),
    # Performance / privacy baseline
    "browser.cache.memory.capacity": (32768, False),
    "browser.cache.memory.max_entry_size": (5120, False),
    "browser.cache.disk.capacity": (1048576, False),
    "browser.cache.disk.smart_size.enabled": (False, False),
    "browser.cache.disk.max_entry_size": (102400, False),
    "image.cache.size": (16777216, False),
    "browser.sessionstore.interval": (300000, False),
    "browser.sessionstore.max_tabs_undo": (5, False),
    "browser.sessionstore.max_windows_undo": (1, False),
    "browser.sessionhistory.max_total_viewers": (2, False),
    "nglayout.initialpaint.delay": (0, False),
    "nglayout.initialpaint.delay_in_oopif": (0, False),
    "network.http.max-persistent-connections-per-server": (8, False),
    "network.http.speculative-parallel-limit": (20, False),
    "network.prefetch-next": (True, False),
    "network.dns.disablePrefetch": (False, True),
    "network.dns.disablePrefetchFromHTTPS": (False, True),
    "browser.urlbar.speculativeConnect.enabled": (True, False),
    "browser.tabs.unloadOnLowMemory": (True, False),
    "browser.tabs.min_inactive_duration_before_unload": (60000, False),
    "browser.tabs.remote.warmup.enabled": (False, False),
    "dom.ipc.processCount": (2, False),
    "dom.ipc.processCount.webIsolated": (1, False),
    "fission.webContentIsolationStrategy": (2, False),
    "dom.ipc.processPrelaunch.enabled": (False, False),
    "dom.ipc.processPrelaunch.fission.number": (0, False),
    "dom.ipc.keepProcessesAlive.privilegedabout": (0, False),
    "network.dnsCacheExpiration": (600, False),
    "browser.contentblocking.category": ("strict", True),
    "toolkit.cosmeticAnimations.enabled": (False, False),
    "browser.tabs.hoverPreview.enabled": (False, False),
    "javascript.options.ion.threshold": (75, False),
}

EXPECTED_FILTER_LISTS = {
    "user-filters", "ublock-filters", "ublock-badware", "ublock-privacy",
    "ublock-quick-fixes", "ublock-unbreak", "easylist", "easyprivacy",
    "urlhaus-1", "plowe-0", "ublock-annoyances", "adguard-cookies",
    "adguard-popup-overlays", "adguard-spyware-url", "fanboy-ai-suggestions",
    "curben-phishing",
}

REQUIRED_PATHS = [
    "AppRun",
    "firefox-air.desktop",
    "firefox-air.png",
    "usr/share/applications/firefox-air.desktop",
    "usr/share/metainfo/firefox-air.metainfo.xml",
    "usr/lib/firefox/firefox",
    "usr/lib/firefox/libxul.so",
    "usr/lib/firefox/gfxtest",
    "usr/lib/firefox/mozilla.cfg",
    "usr/lib/firefox/defaults/pref/autoconfig.js",
    "usr/lib/firefox/distribution/policies.json",
    "usr/lib/firefox/distribution/extensions/uBlock0@raymondhill.net.xpi",
]

REMOVED_PATHS = [
    "usr/lib/firefox/libonnxruntime.so",
    "usr/lib/firefox/libmozinference.so",
    "usr/lib/firefox/pingsender",
    "usr/lib/firefox/crashreporter",
    "usr/lib/firefox/crashhelper",
    "usr/lib/firefox/updater",
    "usr/lib/firefox/updater.ini",
    "usr/lib/firefox/update-settings.ini",
    "usr/lib/firefox/icons/updater.png",
]

passed = 0
failed = 0


def ok(msg: str) -> None:
    global passed
    passed += 1
    print(f"PASS  {msg}", flush=True)


def fail(msg: str) -> None:
    global failed
    failed += 1
    print(f"FAIL  {msg}", flush=True)


def check(cond: bool, msg: str, detail: str | None = None) -> bool:
    if cond:
        ok(msg)
    else:
        fail(msg + (f" ({detail})" if detail else ""))
    return cond


# --------------------------------------------------------------------------
# Marionette client


class Marionette:
    def __init__(self, port: int, timeout: float = 30.0):
        self.port = port
        self.timeout = timeout
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except OSError as exc:
                last = exc
                time.sleep(0.25)
        else:
            raise RuntimeError(f"could not connect to Marionette on port {port}: {last}")
        self.sock.settimeout(timeout)
        self.buf = b""
        self.msg_id = 0
        self.handshake = self._read_packet()

    def _read_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("Marionette connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _read_packet(self):
        while b":" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise EOFError("Marionette connection closed")
            self.buf += chunk
        idx = self.buf.index(b":")
        length = int(self.buf[:idx])
        self.buf = self.buf[idx + 1:]
        return json.loads(self._read_exact(length).decode("utf-8"))

    def cmd(self, name: str, params: dict | None = None, timeout: float | None = None):
        self.msg_id += 1
        mid = self.msg_id
        payload = json.dumps([0, mid, name, params or {}]).encode("utf-8")
        self.sock.sendall(str(len(payload)).encode() + b":" + payload)
        old_timeout = self.sock.gettimeout()
        if timeout:
            self.sock.settimeout(timeout)
        try:
            while True:
                pkt = self._read_packet()
                if pkt[0] == 1 and pkt[1] == mid:
                    if pkt[2]:
                        err = pkt[2]
                        raise RuntimeError(f"{name}: {err.get('error', err)} {err.get('message', '')}")
                    return pkt[3]
        finally:
            if timeout:
                self.sock.settimeout(old_timeout)

    def new_session(self):
        r = self.cmd("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        return r

    def reconnect(self):
        """Open a fresh Marionette session so the content context binds to the currently selected tab."""
        self.close()
        time.sleep(0.5)
        self.__init__(self.port, timeout=self.timeout)
        return self.new_session()

    def set_context(self, value: str):
        self.cmd("Marionette:SetContext", {"value": value})

    def script(self, script: str, args=None):
        return self.cmd("WebDriver:ExecuteScript", {"script": script, "args": args or [], "sandbox": "system"})

    def async_script(self, script: str, args=None, timeout: float = 40):
        res = self.cmd(
            "WebDriver:ExecuteAsyncScript",
            {"script": script, "args": args or [], "sandbox": "system"},
            timeout=timeout,
        )
        # The scripts pass their JSON payload as the async callback result, which
        # Marionette wraps twice ({"value": {"value": "<json>"}}).
        if isinstance(res, dict) and isinstance(res.get("value"), dict) and "value" in res["value"]:
            return {"value": res["value"]["value"]}
        return res

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Local ad-block test server


AD_TEST_PAGE = b"""<!doctype html>
<html><head><meta charset="utf-8"><title>FireFox Air ad-block test</title></head>
<body>
<h1>Ad-block test</h1>
<script>
fetch("https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js")
  .then(r => { document.documentElement.dataset.adblock = "allowed"; })
  .catch(e => { document.documentElement.dataset.adblock = "blocked"; });
</script>
</body></html>
"""


class AdTestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/page.html"):
            body = AD_TEST_PAGE
            ctype = "text/html; charset=utf-8"
        else:
            body = b"ok"
            ctype = "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start_ad_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), AdTestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


# --------------------------------------------------------------------------
# Helpers


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_port(port: int, proc: subprocess.Popen, timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.25)
    return False


def launch_browser(appimage: Path, profile: Path, port: int, log_path: Path, extra_env=None, recommended: bool = True):
    profile.mkdir(parents=True, exist_ok=True)
    user_js = f'user_pref("marionette.port", {port});\n'
    if not recommended:
        # Stops Marionette from overriding app defaults with automation-only
        # prefs (e.g. browser.tabs.unloadOnLowMemory=false).
        user_js += 'user_pref("remote.prefs.recommended", false);\n'
    (profile / "user.js").write_text(user_js, encoding="utf-8")
    env = os.environ.copy()
    env.update({
        "MOZ_HEADLESS": "1",
        "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1",
        "FIREFOX_AIR_PROFILE_DIR": str(profile),
    })
    if extra_env:
        env.update(extra_env)
    log = open(log_path, "wb")
    proc = subprocess.Popen(
        [str(appimage), "--headless", "--marionette", "--no-remote", "about:blank"],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    proc._log_file = log  # type: ignore[attr-defined]
    return proc


def stop_browser(proc: subprocess.Popen):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
    log = getattr(proc, "_log_file", None)
    if log:
        log.close()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# Checks


def check_artifact(appimage: Path, workdir: Path) -> None:
    print("\n== Artifact ==")
    checksum_file = appimage.with_name(appimage.name + ".sha256")
    if checksum_file.exists():
        expected = checksum_file.read_text(encoding="utf-8").split()[0]
        actual = sha256_file(appimage)
        check(actual == expected, f"SHA-256 matches {checksum_file.name}", f"{actual} != {expected}")
    else:
        fail(f"missing checksum sidecar {checksum_file}")

    r = subprocess.run([str(appimage), "--version"], capture_output=True, text=True, timeout=60)
    check(
        r.returncode == 0 and EXPECTED_FIREFOX_VERSION in r.stdout,
        f"--version reports {EXPECTED_FIREFOX_VERSION}",
        f"rc={r.returncode} stdout={r.stdout.strip()!r} stderr={r.stderr.strip()!r}",
    )

    extract_dir = workdir / "extract"
    extract_dir.mkdir()
    r = subprocess.run(
        [str(appimage), "--appimage-extract"],
        cwd=extract_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    appdir = extract_dir / "squashfs-root"
    if not check(r.returncode == 0 and appdir.is_dir(), "AppImage extracts with --appimage-extract", r.stderr.strip()[-300:]):
        return

    for rel in REQUIRED_PATHS:
        check((appdir / rel).exists(), f"AppDir contains {rel}")
    for size in (32, 48, 64, 128, 256, 512):
        check(
            (appdir / f"usr/share/icons/hicolor/{size}x{size}/apps/firefox-air.png").exists(),
            f"AppDir contains {size}x{size} icon",
        )
    for rel in REMOVED_PATHS:
        check(not (appdir / rel).exists(), f"AppDir omits {rel}")

    for rel, src in [
        ("usr/lib/firefox/mozilla.cfg", ROOT / "config/mozilla.cfg"),
        ("usr/lib/firefox/defaults/pref/autoconfig.js", ROOT / "config/autoconfig.js"),
        ("usr/lib/firefox/distribution/policies.json", ROOT / "config/policies.json"),
    ]:
        if (appdir / rel).exists() and src.exists():
            check(
                sha256_file(appdir / rel) == sha256_file(src),
                f"embedded {rel} matches workspace config",
            )

    xpi = appdir / "usr/lib/firefox/distribution/extensions/uBlock0@raymondhill.net.xpi"
    if xpi.exists():
        check(
            sha256_file(xpi) == "8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe",
            "embedded uBlock Origin XPI matches pinned 1.78.2 checksum",
        )


def marionette_chrome_checks(m: Marionette) -> dict:
    prefs_json = json.dumps(list(EXPECTED_PREFS))
    script = r"""
const names = %s;
function getPref(name) {
  const type = Services.prefs.getPrefType(name);
  let value = null;
  try {
    if (type === Services.prefs.PREF_BOOL) value = Services.prefs.getBoolPref(name);
    else if (type === Services.prefs.PREF_INT) value = Services.prefs.getIntPref(name);
    else if (type === Services.prefs.PREF_STRING) value = Services.prefs.getStringPref(name);
  } catch (e) { value = "ERR:" + e; }
  return {type, value, locked: Services.prefs.prefIsLocked(name)};
}
const prefs = {};
for (const n of names) prefs[n] = getPref(n);
let policies = {};
try { policies = Services.policies.getActivePolicies(); } catch (e) { policies = {error: String(e)}; }
return JSON.stringify({
  status: Services.policies.status,
  policyKeys: Object.keys(policies).sort(),
  policies,
  prefs,
});
""" % prefs_json
    return json.loads(m.script(script)["value"])


def check_policies_and_prefs(data: dict, skip_prefs: set[str] | None = None) -> None:
    skip_prefs = skip_prefs or set()
    print("\n== Policies and prefs (fresh profile) ==")
    check(data["status"] == 1, "enterprise policy engine is ACTIVE (status=1)", f"status={data['status']}")
    keys = data["policyKeys"]
    missing = [k for k in EXPECTED_POLICIES if k not in keys]
    extra = [k for k in keys if k not in EXPECTED_POLICIES]
    check(not missing and not extra, f"all {len(EXPECTED_POLICIES)} expected policies are active", f"missing={missing} extra={extra}")

    policies = data["policies"]
    check(policies.get("AIControls", {}).get("Default", {}).get("Value") == "blocked", "AIControls blocks AI by default")
    check(policies.get("DisableTelemetry") is True, "DisableTelemetry policy is active")
    check(policies.get("ExtensionUpdate") is False, "ExtensionUpdate is disabled")
    check(policies.get("UserMessaging", {}).get("WhatsNew") is False, "UserMessaging.WhatsNew is disabled")
    fh = policies.get("FirefoxHome", {})
    check(
        fh.get("Search") is True
        and fh.get("TopSites") is False
        and fh.get("Stories") is False
        and fh.get("Pocket") is False
        and fh.get("Weather") is False
        and fh.get("Widgets", {}).get("Enabled") is False,
        "FirefoxHome is search-only (no top sites, stories, Pocket, weather or widgets)",
    )
    tp = policies.get("EnableTrackingProtection", {})
    check(tp.get("Value") is True and tp.get("Category") == "strict" and tp.get("Locked") is True, "strict tracking protection is enforced")
    es = policies.get("ExtensionSettings", {})
    check(es.get("*", {}).get("installation_mode") == "blocked", "unmanaged extension installs are blocked")
    check(es.get("uBlock0@raymondhill.net", {}).get("installation_mode") == "force_installed", "uBlock Origin is force-installed")
    third = policies.get("3rdparty", {}).get("Extensions", {}).get("uBlock0@raymondhill.net", {})
    user_settings = dict(third.get("userSettings", []))
    check(
        user_settings.get("hyperlinkAuditingDisabled") == "true"
        and user_settings.get("cnameUncloakEnabled") == "true"
        and user_settings.get("prefetchingDisabled") == "false",
        "uBlock Origin managed userSettings are delivered",
    )
    lists = third.get("toOverwrite", {}).get("filterLists", [])
    check(set(lists) == EXPECTED_FILTER_LISTS and len(lists) == 16, "3rdparty policy configures all 16 filter lists", f"got {lists}")

    prefs = data["prefs"]
    bad = []
    checked = 0
    for name, (expected, must_lock) in EXPECTED_PREFS.items():
        if name in skip_prefs:
            continue
        checked += 1
        got = prefs.get(name, {})
        if got.get("type") == 0 or got.get("value") != expected or (must_lock and not got.get("locked")):
            bad.append(f"{name}: expected {expected!r}{' (locked)' if must_lock else ''}, got {got}")
    check(not bad, f"all {checked} key prefs have the expected values/locks", "; ".join(bad[:5]))


def query_ubo_current(m: Marionette) -> dict:
    js = r"""
const done = arguments[arguments.length - 1];
(async () => {
  try {
    // Marionette's content sandbox sees extension pages through an Xray wrapper;
    // use wrappedJSObject to reach the WebExtension `browser` API and µBlock state.
    const page = window.wrappedJSObject;
    if (!page || !page.browser || !page.browser.runtime) {
      done({value: JSON.stringify({error: "no browser.runtime", href: location.href})});
      return;
    }
    const bg = await page.browser.runtime.getBackgroundPage();
    const u = bg && bg.wrappedJSObject && bg.wrappedJSObject.µBlock;
    if (!u) {
      done({value: JSON.stringify({error: "no µBlock on background page", href: location.href})});
      return;
    }
    const out = {
      href: location.href,
      hasU: !!u,
      readyToFilter: !!u.readyToFilter,
      selectedFilterLists: u.selectedFilterLists || [],
      userSettings: {
        prefetchingDisabled: u.userSettings.prefetchingDisabled,
        hyperlinkAuditingDisabled: u.userSettings.hyperlinkAuditingDisabled,
        cnameUncloakEnabled: u.userSettings.cnameUncloakEnabled,
      },
      requestStats: {
        blockedCount: u.requestStats.blockedCount,
        allowedCount: u.requestStats.allowedCount,
      },
    };
    done({value: JSON.stringify(out)});
  } catch (e) {
    done({value: JSON.stringify({error: String(e), href: location.href})});
  }
})();
"""
    r = m.async_script(js, timeout=30)
    val = r.get("value") if isinstance(r, dict) else None
    if isinstance(val, str):
        return json.loads(val)
    return {"error": f"unexpected response: {r!r}"}


def open_ubo_dashboard(m: Marionette) -> str:
    """Open the uBO dashboard in a new selected tab from chrome context; returns its URL."""
    m.set_context("chrome")
    script = r"""
const uuids = JSON.parse(Services.prefs.getStringPref("extensions.webextensions.uuids", "{}"));
const uuid = uuids["uBlock0@raymondhill.net"];
if (!uuid) return JSON.stringify({error: "no uBO uuid"});
const tab = gBrowser.addTab(`moz-extension://${uuid}/dashboard.html`, {
  triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
  skipAnimation: true,
});
gBrowser.selectedTab = tab;
return JSON.stringify({uuid, url: `moz-extension://${uuid}/dashboard.html`});
"""
    return json.loads(m.script(script)["value"])["url"]


def get_ubo_state(m: Marionette) -> dict:
    """Open the uBO dashboard in a new tab and read its runtime state from content context."""
    url = open_ubo_dashboard(m)
    # A new session binds its default content browsing context to the selected
    # tab; an existing session stays bound to the tab it started on.
    time.sleep(5)
    m.reconnect()
    result = {"error": "no attempt"}
    for _ in range(15):
        result = query_ubo_current(m)
        if result.get("readyToFilter") and len(result.get("selectedFilterLists", [])) >= 16:
            break
        time.sleep(2)
    result.setdefault("href", url)
    return result


def check_ubo(m: Marionette) -> dict:
    print("\n== uBlock Origin ==")
    m.set_context("chrome")
    js = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
  const addon = await AddonManager.getAddonByID("uBlock0@raymondhill.net");
  done({value: JSON.stringify(addon ? {
    id: addon.id, version: addon.version, isActive: addon.isActive,
    appDisabled: addon.appDisabled, userDisabled: addon.userDisabled,
    scope: addon.scope,
    signedState: typeof addon.getSignedState === "function" ? await addon.getSignedState() : addon.signedState,
    profileScopes: {PROFILE: AddonManager.SCOPE_PROFILE, APPLICATION: AddonManager.SCOPE_APPLICATION, SYSTEM: AddonManager.SCOPE_SYSTEM, TEMPORARY: AddonManager.SCOPE_TEMPORARY},
  } : null)});
})();
"""
    r = m.async_script(js, timeout=20)
    addon = json.loads(r["value"])
    if not check(addon is not None, "uBlock Origin is installed in the browser"):
        return {}
    check(addon["id"] == "uBlock0@raymondhill.net" and addon["version"] == EXPECTED_UBO_VERSION, f"uBlock Origin {EXPECTED_UBO_VERSION} is installed", str(addon))
    check(addon["isActive"] and not addon["appDisabled"] and not addon["userDisabled"], "uBlock Origin is active and not disabled")
    check(addon["scope"] == addon["profileScopes"]["PROFILE"], "uBlock Origin is installed in the profile scope (from distribution XPI)", str(addon.get("scope")))

    state = get_ubo_state(m)
    if not check(not state.get("error"), "uBlock Origin background page is reachable", str(state.get("error"))[:300]):
        return state
    check(state.get("hasU") is True and state.get("readyToFilter") is True, "uBlock Origin finished loading filters (readyToFilter=true)")
    lists = set(state.get("selectedFilterLists", []))
    missing = sorted(EXPECTED_FILTER_LISTS - lists)
    check(not missing and len(lists) == 16, "uBlock Origin selected all 16 configured filter lists", f"missing={missing} got={sorted(lists)}")
    us = state.get("userSettings", {})
    check(
        us.get("hyperlinkAuditingDisabled") is True
        and us.get("cnameUncloakEnabled") is True
        and us.get("prefetchingDisabled") is False,
        "uBlock Origin applied managed userSettings",
        str(us),
    )
    return state


def check_ad_block(m: Marionette, port: int, ubo_before: dict, dashboard_url: str) -> None:
    print("\n== Live ad-blocking test ==")
    # Reuse the tab that is already the current content browsing context (the
    # uBO dashboard) and navigate it to the local test page.
    m.set_context("content")
    test_url = f"http://127.0.0.1:{port}/page.html"
    m.cmd("WebDriver:Navigate", {"url": test_url}, timeout=30)
    value = None
    for _ in range(15):
        try:
            r = m.script(
                'return JSON.stringify({href: location.href, value: document.documentElement ? document.documentElement.dataset.adblock || null : null, title: document.title});'
            )
            d = json.loads(r["value"])
            value = d
            if d.get("value"):
                break
        except Exception as exc:
            print(f"      (waiting for test page: {exc})")
        time.sleep(1)
    check(value is not None and value.get("href", "").startswith("http://127.0.0.1"), "local ad-block test page loaded", str(value))
    check(value is not None and value.get("value") == "blocked", "request to googlesyndication ad script was blocked by uBlock Origin", str(value))

    # Confirm uBO's blocked counter increased by navigating the same tab back to
    # the extension dashboard and reading requestStats again.
    m.cmd("WebDriver:Navigate", {"url": dashboard_url}, timeout=30)
    time.sleep(3)
    after = query_ubo_current(m)
    before_count = (ubo_before.get("requestStats") or {}).get("blockedCount", 0)
    after_count = (after.get("requestStats") or {}).get("blockedCount", 0)
    check(after_count > before_count, "uBlock Origin blocked-request counter increased", f"before={before_count} after={after_count}")


def check_prefs_without_automation_overrides(appimage: Path, workdir: Path) -> None:
    """Launch without Marionette's recommended prefs so every pref reflects real app defaults."""
    print("\n== Prefs without Marionette automation overrides ==")
    profile = workdir / "real-prefs-profile"
    port = free_port()
    proc = launch_browser(appimage, profile, port, workdir / "real-prefs.log", recommended=False)
    m = None
    try:
        if not check(wait_for_port(port, proc), "headless Firefox started with remote.prefs.recommended=false"):
            return
        m = Marionette(port, timeout=40)
        m.new_session()
        m.set_context("chrome")
        check(
            m.script('return Services.prefs.getBoolPref("remote.prefs.recommended", true) === false;')["value"] is True,
            "automation recommended-prefs overrides are disabled for this check",
        )
        data = marionette_chrome_checks(m)
        check(data["status"] == 1, "enterprise policies remain active without automation prefs")
        check_policies_and_prefs(data)
    finally:
        if m:
            m.close()
        stop_browser(proc)


def check_profile_isolation(appimage: Path, workdir: Path) -> None:
    print("\n== AppRun profile handling ==")
    xdg = workdir / "xdgconfig"
    profile = xdg / "firefox-air"
    port = free_port()
    env = {
        "MOZ_HEADLESS": "1",
        "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1",
        "XDG_CONFIG_HOME": str(xdg),
    }
    env.pop("FIREFOX_AIR_PROFILE_DIR", None)
    # launch_browser() adds FIREFOX_AIR_PROFILE_DIR, so start this instance directly.
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "user.js").write_text(
        f'user_pref("marionette.port", {port});\nuser_pref("remote.prefs.recommended", false);\n',
        encoding="utf-8",
    )
    full_env = os.environ.copy()
    full_env.update(env)
    full_env.pop("FIREFOX_AIR_PROFILE_DIR", None)
    log_path = workdir / "profile-isolation.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(
            [str(appimage), "--headless", "--marionette", "--no-remote", "about:blank"],
            env=full_env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            if not check(wait_for_port(port, proc), "AppImage starts with XDG_CONFIG_HOME and no explicit profile"):
                return
            m = Marionette(port, timeout=20)
            try:
                r = m.new_session()
                actual_profile = r.get("capabilities", {}).get("moz:profile", "")
                check(Path(actual_profile).resolve() == profile.resolve(), f"default profile is $XDG_CONFIG_HOME/firefox-air", actual_profile)
                m.set_context("chrome")
                in_app = json.loads(m.script('return JSON.stringify({cfg: Services.prefs.getStringPref("general.config.filename") === "mozilla.cfg", ai: Services.prefs.getStringPref("browser.ai.control.default") === "blocked"});')["value"])
                check(in_app.get("cfg") and in_app.get("ai"), "startup config is active in the default isolated profile", str(in_app))
            finally:
                m.close()
        finally:
            stop_browser(proc)
    check((profile / "prefs.js").exists() or (profile / "times.json").exists(), "isolated profile directory was initialized")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("appimage", nargs="?", default=str(DEFAULT_APPIMAGE), help="path to the FireFox Air AppImage")
    parser.add_argument("--skip-extract", action="store_true", help="skip AppDir extraction checks")
    args = parser.parse_args()

    appimage = Path(args.appimage).resolve()
    if not appimage.is_file():
        print(f"AppImage not found: {appimage}", file=sys.stderr)
        return 2
    if not os.access(appimage, os.X_OK):
        print(f"AppImage is not executable: {appimage}", file=sys.stderr)
        return 2

    workdir = Path(tempfile.mkdtemp(prefix="firefox-air-verify-"))
    proc = None
    server = None
    m = None
    try:
        if not args.skip_extract:
            check_artifact(appimage, workdir)

        print("\n== Launching AppImage on a fresh profile ==")
        profile = workdir / "profile"
        port = free_port()
        log_path = workdir / "firefox.log"
        proc = launch_browser(appimage, profile, port, log_path)
        if not check(wait_for_port(port, proc), "headless Firefox started and Marionette is listening", log_path.read_text(errors="replace")[-500:] if log_path.exists() else None):
            return 1
        m = Marionette(port, timeout=40)
        session = m.new_session()
        actual_profile = session.get("capabilities", {}).get("moz:profile", "")
        check(Path(actual_profile).resolve() == profile.resolve(), "browser uses the profile passed by AppRun", actual_profile)
        check((profile / "compatibility.ini").exists() or (profile / "times.json").exists() or (profile / "prefs.js").exists(), "fresh profile directory is populated")
        m.set_context("chrome")
        data = marionette_chrome_checks(m)
        # Marionette's recommended prefs override this one to false for automation;
        # it is verified on a second launch without those overrides.
        check_policies_and_prefs(data, skip_prefs={"browser.tabs.unloadOnLowMemory"})
        ubo_state = check_ubo(m)

        server, http_port = start_ad_server()
        dashboard_url = ubo_state.get("href", "").split("#", 1)[0]
        if dashboard_url.startswith("moz-extension://"):
            check_ad_block(m, http_port, ubo_state, dashboard_url)
        else:
            fail("could not determine uBO dashboard URL for live ad-block test")

        stop_browser(proc)
        proc = None
        check_prefs_without_automation_overrides(appimage, workdir)
        check_profile_isolation(appimage, workdir)

    finally:
        if m:
            m.close()
        if proc:
            stop_browser(proc)
        if server:
            server.shutdown()
            server.server_close()
        if failed:
            ff_log = workdir / "firefox.log"
            if ff_log.exists():
                print("\nLast lines of firefox.log:")
                print("\n".join(ff_log.read_text(errors="replace").splitlines()[-15:]))
        if failed or os.environ.get("KEEP_VERIFY_LOGS") == "1":
            print(f"\nLogs kept at: {workdir}")
        else:
            shutil.rmtree(workdir, ignore_errors=True)

    print(f"\nResult: {passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

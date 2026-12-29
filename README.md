# FireFox Air

A repackaged, de-bloated Firefox 162.0.2 for x86_64 Linux (AppImage) and Windows x64 (installer EXE and portable ZIP), with AI features removed/blocked, telemetry and promotional content stripped, startup/network tuning applied, and a locked-down uBlock Origin 1.78.2 preconfigured with enhanced filter lists.

This is an **unofficial repack** of the official Mozilla Firefox binary plus the official signed uBlock Origin add-on. It is not affiliated with or endorsed by Mozilla or the uBlock Origin authors.

## Deliverables

| File | Platform | Notes |
| --- | --- | --- |
| `dist/FireFox-Air-162.0.2-x86_64.AppImage` | Linux x86_64 | 112 MiB (116,541,944 bytes), zstd compression, executable |
| `dist/FireFox-Air-162.0.2-x86_64.AppImage.sha256` | Linux x86_64 | Checksum of the shipped AppImage |
| `dist/FireFox-Air-162.0.2-win64-setup.exe` | Windows x64 | 98.4 MiB (103,143,745 bytes), per-user NSIS installer |
| `dist/FireFox-Air-162.0.2-win64-setup.exe.sha256` | Windows x64 | Checksum of the installer EXE |
| `dist/FireFox-Air-162.0.2-win64-portable.zip` | Windows x64 | 138.5 MiB (145,183,803 bytes), extract-and-run portable folder |
| `dist/FireFox-Air-162.0.2-win64-portable.zip.sha256` | Windows x64 | Checksum of the portable ZIP |

Current local artifact checksums:

```text
4fa86451a713bbef670f5e0345e3b8bb173930e98b3b87c5bec25116a7e57504  FireFox-Air-162.0.2-x86_64.AppImage
85c904333695e65e3e47693f604d02786d3a654ba0e301674bc8d3fb8418cb68  FireFox-Air-162.0.2-win64-setup.exe
caf572e750b6ee0d95543a5472a61487eee5cd32d47260866aff9cfb8dbe58e4  FireFox-Air-162.0.2-win64-portable.zip
```

Verify before running. On Linux:

```sh
cd dist
sha256sum -c FireFox-Air-162.0.2-x86_64.AppImage.sha256
```

On Windows (PowerShell):

```powershell
cd dist
Get-FileHash -Algorithm SHA256 .\FireFox-Air-162.0.2-win64-setup.exe
Get-Content .\FireFox-Air-162.0.2-win64-setup.exe.sha256
```

GitHub Actions rebuilds produce fresh artifacts with their own `.sha256` sidecars; always verify the files you download against the sidecar from the same release or workflow run.

## Running

### Linux (AppImage)

```sh
chmod +x dist/FireFox-Air-162.0.2-x86_64.AppImage
./dist/FireFox-Air-162.0.2-x86_64.AppImage
```

- If FUSE is unavailable, run `./FireFox-Air-162.0.2-x86_64.AppImage --appimage-extract-and-run` or set `APPIMAGE_EXTRACT_AND_RUN=1`.
- `--version`, `--help`, and profile-manager flags are passed straight through.
- The desktop entry, AppStream metadata, and 32–512 px icons are inside the AppImage (`usr/share/applications`, `usr/share/metainfo`, `usr/share/icons`). It does not install itself; integrate it with your desktop's AppImage launcher (for example AppImageLauncher) if you want a menu entry.

### Windows (installer EXE or portable ZIP)

**Installer:** verify the checksum, then run `FireFox-Air-162.0.2-win64-setup.exe`:

- Per-user install, no administrator prompt: defaults to `%LOCALAPPDATA%\Programs\FireFox Air`.
- Adds a Start Menu shortcut and starts automatically through `FireFox Air.exe`, which resolves the browser relative to itself and applies the isolated profile. A Desktop shortcut is optional on the Components page.
- Registers an uninstaller in Windows Settings → Apps. Uninstalling removes the program, shortcuts, and registry entries but preserves your profile.
- Silent install: `FireFox-Air-162.0.2-win64-setup.exe /S`. Silent uninstall: `"%LOCALAPPDATA%\Programs\FireFox Air\uninstall.exe" /S`.

**Portable:** extract `FireFox-Air-162.0.2-win64-portable.zip` and run `FireFox Air.exe` inside the `FireFox Air\` folder. It writes nothing into the program folder (no installer, shortcuts, or registry entries), but still uses the default profile in `%APPDATA%` unless you override it as shown below.

Start FireFox Air through `FireFox Air.exe`, not by launching `firefox.exe` directly, so the isolated profile and crash-reporter disable are applied. The Windows artifacts are not code-signed; SmartScreen may warn about an unknown publisher, so verify the SHA-256 and publish from your own repository/release if you want a trusted source.

### Profile

Both builds use their own profile and never touch a normal system Firefox profile:

- Linux default: `${XDG_CONFIG_HOME:-$HOME/.config}/firefox-air`
- Windows default: `%APPDATA%\FireFox Air\Profile`
- Override the location:
  - Linux: `FIREFOX_AIR_PROFILE_DIR=/path/to/profile ./FireFox-Air-*.AppImage`
  - Windows PowerShell: `$env:FIREFOX_AIR_PROFILE_DIR = 'D:\FireFoxAirProfile'; & "$env:LOCALAPPDATA\Programs\FireFox Air\FireFox Air.exe"`
  - Windows cmd: `set FIREFOX_AIR_PROFILE_DIR=D:\FireFoxAirProfile` then run `FireFox Air.exe`
- Or pass a specific profile: `--profile /path/to/profile`, `-profile ...`, `-P name`, `--ProfileManager`. `--version`, `--full-version`, `-v`, `--help`, and `-h` are passed straight through without creating the default profile.

To start clean, close FireFox Air and delete that profile directory. The Windows uninstaller deliberately leaves the profile in place. On first launch uBlock Origin downloads its 16 filter lists (roughly 48 MB of extension storage); until that finishes, filtering is incomplete. Give it a few seconds on a network-connected first run.

## What is removed or disabled

### AI and machine-learning features

- Every AI control category (`browser.ai.control.*`) locked to `blocked`: chatbot, translations, PDF alt-text/OCR, smart tab groups, link-preview key points, Smart Window, speech recognition, generated widgets. `AIControls.Default` is blocked and locked in policy too.
- Chatbot/sidebar AI, page-assist, link previews, AI chat shortcuts, generated widgets, translations UI/quick actions, on-device speech recognition, Smart Window (agent, tab grouping, memories, resume cards, smart form fill, toolbar suggestions), smart tab groups, and semantic-history features switched off at the pref level.
- Removed binaries: Linux `libonnxruntime.so`, `libmozinference.so`; Windows `onnxruntime.dll`, `mozinference.dll` (local inference runtimes). No bundled LLM and no model-cache allowance (`browser.ml.modelCacheMaxSize = 0`).

### Bloat, telemetry, accounts, promotions

- Telemetry, health report, usage upload, crash submission, Normandy/Shield studies, remote improvements, telemetry pings, Firefox Accounts/Sync, onboarding, What's New, extension/feature recommendations, Firefox Labs, More from Mozilla, Pocket, sponsored suggestions, address-bar Quick Suggest/trending/weather/contextual search, recent-search suggestions, search suggestions, visual search.
- New tab is search-only: Top Sites, Highlights, Stories, Pocket, Sponsored content, Weather, Discoverystream sections/promos, and widgets are off; the widget allow-list is blocked.
- Default bookmarks off, first-run/update pages overridden to blank, default-browser checks off, terms-of-use prompt skipped, autofill off, bookmarks toolbar never shown, screenshots component disabled, add-on discovery/recommendation panes and cache off.
- Removed binaries:
  - Linux: `pingsender`, `crashreporter`, `crashhelper`, `updater`, `updater.ini`, `update-settings.ini`, and `icons/updater.png`.
  - Windows: `pingsender.exe`, `crashreporter.exe`, `crashhelper.exe`, `updater.exe`, `updater.ini`, `update-settings.ini`, `maintenanceservice.exe`, `maintenanceservice_installer.exe`, and `default-browser-agent.exe`.
  - Crash reporter is disabled via `MOZ_CRASHREPORTER_DISABLE=1` (set by both launchers). App and extension updates are disabled.

### Kept for a functional browser

Core rendering, SpiderMonkey, networking, PDF viewer (without AI alt text), password manager, bookmarks, history, private browsing, container support, devtools, reader mode, safe browsing, and normal extension APIs. The Linux `gfxtest` helper is retained to avoid noisy graphics diagnostics.

## Performance and privacy tuning

Startup prefs live in `config/mozilla.cfg` (168 entries; 40 locked) loaded through `config/autoconfig.js`. The tuning prefs below are `defaultPref`s, so you can still change them in `about:config`.

- **Content processes:** 2 shared web-content processes (`dom.ipc.processCount=2`), one isolated process per origin for high-value sites only (`fission.webContentIsolationStrategy=2` / `IsolateHighValue`, `dom.ipc.processCount.webIsolated=1`), and no idle extras: content-process prelaunch is off (`dom.ipc.processPrelaunch.enabled=false`, `dom.ipc.processPrelaunch.fission.number=0`), remote-tab warm-up is off (`browser.tabs.remote.warmup.enabled=false`), and the `about:` privileged process is allowed to exit (`dom.ipc.keepProcessesAlive.privilegedabout=0`).
  - Fission stays enabled. Sites using COOP, sites with a saved login, and sites where you have logged in still get their own isolated process; ordinary sites share the 2-process pool. Firefox's default isolates every site in its own process, which multiplies RAM use as tabs accumulate. To restore the strict default, set `fission.webContentIsolationStrategy=1` and `dom.ipc.processCount=8` in `about:config` or in `config/mozilla.cfg`. For more parallelism, raise `dom.ipc.processCount` (for example to 4).
- **Caches and history:** 32 MB memory cache (5 MB max entry; down from 256 MB/20 MB), 16 MB image cache (down from 64 MB), 1 GB fixed-size disk cache with 100 MB max entry and chunk preloading, back/forward cache capped at 2 pages (default auto-calculates up to 8; was 4 in the previous build). The large disk cache absorbs repeat loads while RAM caches stay small.
- **Tabs and state:** low-memory tab unloading enabled on Linux (off by default) with a 1-minute minimum inactive period (default 5 minutes; was 2 minutes in the previous build), undo history limited to 5 tabs / 1 window (default 10 / 3), session restore on demand (including pinned tabs), and a 300 s session-store interval (was 60 s originally; 120 s in the previous build). A 10-minute DNS cache (default 60 s) is kept for speed.
- **Speed:** zero initial-paint and OOPIF paint delay, 8 persistent connections per server, 20 speculative parallel connections, DNS/network prefetch and address-bar speculative connect enabled, preloaded new tab, cosmetic animations and tab hover previews disabled, and a search-only new tab that loads no feeds. Process prelaunch and remote-tab warm-up are disabled to save RAM; first-tab startup may take slightly longer, especially on slow disks.
- **JavaScript engine:** earlier Ion compilation (`javascript.options.ion.threshold=75`, default 1500), an overridable `defaultPref`. This only changes when hot JS functions are optimized; it does not weaken privacy, security, or web APIs.
- **Privacy:** strict tracking protection enforced by policy, uBlock Origin privacy/badware/phishing lists, hyperlink auditing and CNAME cloaking blocked by uBO, safe-browsing-style protections untouched.
- **Not forced:** GPU/WebRender flags and OS sandbox levels are left at Firefox defaults; JavaScript engine settings are unchanged apart from the Ion warm-up threshold above. The browser still follows your system theme, fonts, and hardware acceleration settings.

### Measured effect (Linux AppImage)

Loading 12 tiny local pages on 12 distinct origins in a fresh headless profile, then summing per-process memory from `/proc/<pid>/smaps_rollup`:

| Build | Browser processes | Sum RSS | Sum PSS |
| --- | --- | --- | --- |
| Original (isolate everything, 8 web procs, 3 preallocated, 256 MB mem cache) | 22 | 2681 MB | 936 MB |
| First tuning pass (high-value isolation, 4 web procs, 1 preallocated, 64 MB mem cache) | 11 | 1585 MB | 796 MB |
| **FireFox Air** (high-value isolation, 2 web procs, no preallocated/warm-up process, 32 MB mem cache) | **8** | **1239 MB** (range 1173–1241) | **714 MB** (range 648–715) |

The current build was measured three times (median shown); the older builds were measured once each. Against the original build that is 14 fewer processes, about 1.4 GB less summed RSS, and about 222 MB less summed PSS on the same workload. Against the first tuning pass it is 3 fewer processes, about 346 MB less summed RSS, and about 82 MB less summed PSS. The local pages are tiny, so this primarily shows the process-count reduction; the smaller cache, image-cache, bfcache, and undo limits further lower peak RAM during real browsing. Details and caveats are in `docs/performance.txt`.

`config/policies.json` enables 28 enterprise policies; `mozilla.cfg` is used for prefs the policy engine will not accept (`toolkit.*`, `app.*`, `nglayout.*`, `image.*`, and some others). The same configs, prefs, policies, and signed uBlock Origin build are shipped on Windows; Windows performance was not separately benchmarked.

## uBlock Origin

- **Version:** 1.78.2, the official signed XPI, bundled as `distribution/extensions/uBlock0@raymondhill.net.xpi` (inside `usr/lib/firefox/` in the Linux AppDir, and next to `firefox.exe` in the Windows build) and force-installed by policy.
- **Locked down:** all other extension installs are blocked; extension updates are disabled. uBO's dashboard and popup remain usable for viewing stats and temporary control, while managed settings/filter lists below are forced by policy.
- **Managed settings:** `hyperlinkAuditingDisabled=true`, `cnameUncloakEnabled=true`, `prefetchingDisabled=false` (so Firefox's own prefetch tuning remains effective; uBO's privacy lists still filter).
- **Filter lists (16):**
  - uBlock Origin defaults: `ublock-filters`, `ublock-badware`, `ublock-privacy`, `ublock-quick-fixes`, `ublock-unbreak`, `easylist`, `easyprivacy`, `urlhaus-1`, `plowe-0`, `user-filters`
  - Added: `ublock-annoyances`, `adguard-cookies`, `adguard-popup-overlays`, `adguard-spyware-url`, `fanboy-ai-suggestions`, `curben-phishing`

The managed config is in `config/policies.json` under `3rdparty.Extensions["uBlock0@raymondhill.net"]`.

## Repository layout

```text
config/
  policies.json             Enterprise policies + uBlock Origin managed config
  mozilla.cfg               Startup default/locked prefs (both platforms)
  autoconfig.js             Autoconfig loader
packaging/
  AppRun                    Linux launcher (isolated profile, crash-reporter disable)
  firefox-air.desktop       Linux desktop entry
  firefox-air.metainfo.xml
  windows/
    launcher.c              Native Windows x64 launcher (same profile/flag behavior)
    launcher.rc             Launcher icon + version resource
    firefox-air.ico         Multi-resolution application icon
    firefox-air.nsi         NSIS per-user installer script
assets/                     Custom blue Firefox-style SVG and 32–512 px PNG icons
scripts/
  build-appimage.sh         Reproducible AppImage builder
  verify-appimage.py        Linux end-to-end verifier
  build-windows.py          Windows installer EXE + portable ZIP builder
  verify-windows.py         Windows static artifact verifier
  smoke-windows.ps1         Windows-only silent install/launch/uninstall smoke test
.github/workflows/
  build-windows.yml         GitHub Actions build, verification, smoke test, tag releases
docs/
  verification.txt          Latest Linux verification run (81 passed, 0 failed)
  verification-windows.txt  Latest Windows static verification run (88 passed, 0 failed)
  performance.txt           Linux memory/process benchmark before vs. after tuning
dist/
  FireFox-Air-162.0.2-x86_64.AppImage(.sha256)
  FireFox-Air-162.0.2-win64-setup.exe(.sha256)
  FireFox-Air-162.0.2-win64-portable.zip(.sha256)
```

## Building

### Linux AppImage

Requirements: Linux x86_64 with `/bin/sh`, coreutils, `tar`, `xz`, `sha256sum`, `curl` or `wget`, and `mksquashfs`/`mkfs` tools supplied by the extracted `appimagetool` AppImage (FUSE not required; the script extracts it). Python 3 is only needed for verification.

```sh
./scripts/build-appimage.sh
```

The script:

1. Downloads the pinned official Firefox 162.0.2 en-US tarball, the pinned signed uBlock Origin 1.78.2 XPI, and appimagetool into `~/.cache/firefox-air-build` if missing.
2. Verifies SHA-256 for all inputs:
   - Firefox tarball: `3d49013a713e8b3d17782bfc691fc1990f8a29b95c6548b6916b9c7a15106a31`
   - uBlock Origin XPI: `8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe`
   - appimagetool AppImage: `e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03`
3. Extracts Firefox, prunes AI runtimes and update/crash helpers, installs configs and uBO, adds AppRun/desktop/icons/metadata, sets world-readable permissions.
4. Packages a zstd-compressed AppImage into `dist/` and writes its `.sha256`.

Environment overrides: `DOWNLOAD_DIR`, `FIREFOX_TARBALL`, `UBO_XPI`, `APPIMAGETOOL`/`APPIMAGETOOL_FILE`, `BUILD_DIR`, `OUTPUT_DIR`, `SKIP_SHA256=1`.

Rebuilds are functionally equivalent but not guaranteed byte-identical (squashfs timestamps and appimagetool's runtime download can change the archive hash). The checksum above matches the shipped artifact.

Pinned sources:

- `https://archive.mozilla.org/pub/firefox/releases/162.0.2/linux-x86_64/en-US/firefox-162.0.2.tar.xz`
- `https://addons.mozilla.org/firefox/downloads/file/5456990/ublock_origin-1.78.2.xpi`
- `https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage`

### Windows x64 installer and portable ZIP

`scripts/build-windows.py` repackages the official Firefox 162.0.2 Windows x64 installer payload with the same configs, policies, pruning, and signed uBlock Origin XPI, adds the native `FireFox Air.exe` launcher (icon + version resource), and builds:

- `dist/FireFox-Air-162.0.2-win64-setup.exe` — per-user NSIS installer (Unicode, solid LZMA)
- `dist/FireFox-Air-162.0.2-win64-portable.zip` — portable folder (`FireFox Air\`)
- a `.sha256` sidecar for each artifact

On Windows, requirements are Python 3, Visual Studio 2022 C++ build tools (`vcvars64.bat`, `cl`, `rc`, `link`, or Zig as fallback), NSIS 3, and 7-Zip:

```powershell
python scripts/build-windows.py
python scripts/verify-windows.py
pwsh ./scripts/smoke-windows.ps1   # disposable Windows machine / CI only; add -Force to overwrite a prior test install/profile
```

On Linux, the same script cross-builds the installer with 7-Zip, NSIS, Zig (`zig cc` for the x64 launcher), and `llvm-rc`/`llvm-cvtres` for the launcher resource:

```sh
python3 scripts/build-windows.py
python3 scripts/verify-windows.py
```

The builder auto-detects tools from `PATH`, standard Windows install paths, or `~/.cache/firefox-air-build` (`7z-linux/7zz`, `toolchain/nsis`, `toolchain/zig`). Overrides: `DOWNLOAD_DIR`, `FIREFOX_SETUP`, `UBO_XPI`, `BUILD_DIR`, `OUTPUT_DIR`, `SEVENZIP`, `MAKENSIS`, `ZIG`, `FIREFOX_AIR_CC=auto|msvc|zig`, `SKIP_SHA256=1`; pass `--no-portable` to skip the ZIP.

What the builder does:

1. Downloads the pinned official `Firefox Setup 162.0.2.exe` and signed uBlock Origin 1.78.2 XPI into `~/.cache/firefox-air-build` if missing and verifies SHA-256:
   - Firefox Windows setup EXE: `5c5920bc40f1bc130adfefa1a97ccf39153f9fac7ebcacbb40788f605a7d7b93`
   - uBlock Origin XPI: `8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe`
2. Extracts the installer's `core/` payload with 7-Zip and prunes the AI runtimes, updater, maintenance service, default-browser helper, and crash/telemetry helpers.
3. Copies `mozilla.cfg`, `defaults/pref/autoconfig.js`, `distribution/policies.json`, and the untouched signed XPI, then adds `FireFox Air.exe`.
4. Compiles `packaging/windows/firefox-air.nsi` into the installer EXE, builds the portable ZIP, and writes both `.sha256` sidecars.

Rebuilds are functionally equivalent but not guaranteed byte-identical (archive timestamps, NSIS/compiler versions, and compression details can change hashes). The checksums above match the local artifacts in this checkout; CI rebuilds write fresh sidecars.

Pinned Windows sources:

- `https://archive.mozilla.org/pub/firefox/releases/162.0.2/win64/en-US/Firefox%20Setup%20162.0.2.exe`
- `https://addons.mozilla.org/firefox/downloads/file/5456990/ublock_origin-1.78.2.xpi`

### GitHub Actions: build, test, and tag releases

`.github/workflows/build-windows.yml` runs on `windows-latest`:

- **Triggers:** manual `workflow_dispatch`; pull requests touching `config/`, `packaging/windows/`, the Windows scripts, or the workflow (build/verify/smoke only); and tag pushes matching `v*`.
- **Build job:** checks out the repo, ensures NSIS is available (install via Chocolatey only if missing), runs `scripts/build-windows.py`, runs `scripts/verify-windows.py --write-report docs/verification-windows.txt`, runs `scripts/smoke-windows.ps1`, and uploads the installer, portable ZIP, sidecars, and verification report as the `firefox-air-windows` workflow artifact (14-day retention).
- **Release job (tags only):** a separate job with `contents: write` creates the GitHub Release for the tag or updates it, uploading the installer, portable ZIP, and both `.sha256` files.

The smoke test on the Windows runner silently installs the EXE, checks installed config hashes and the pinned uBO XPI, launches `FireFox Air.exe --headless --no-remote --screenshot ...` to confirm the launcher starts the browser and initializes `%APPDATA%\FireFox Air\Profile`, then silently uninstalls and verifies shortcuts/registry cleanup while the profile is preserved. It is destructive and refuses to run over an existing install/profile unless given `-Force`, so only run it on a disposable Windows machine or CI.

Publish a release from a git checkout pushed to GitHub:

```sh
git tag v162.0.2
git push origin v162.0.2
```

The workflow then creates/updates the `v162.0.2` GitHub Release with the Windows assets. `dist/` does not need to be committed for CI releases, though the local artifacts listed above are present in this workspace.

## Verification

### Linux AppImage

```sh
python3 scripts/verify-appimage.py
# or: python3 scripts/verify-appimage.py path/to/FireFox-Air-162.0.2-x86_64.AppImage
```

The verifier runs headless against a fresh temporary profile and checks:

- AppImage checksum and `--version` output
- Extracted AppDir contents, exact config matches, pinned uBO XPI, and absence of pruned AI/updater binaries
- Policy engine active with all 28 policies; key policy settings and 110 prefs with expected values/locks
- uBlock Origin 1.78.2 installed/active; all 16 filter lists selected; managed user settings applied; `readyToFilter=true`
- A live request on a local test page to `pagead2.googlesyndication.com` is blocked and uBO's blocked counter rises
- Prefs hold with Marionette's automation overrides disabled
- AppRun's default profile resolution under `XDG_CONFIG_HOME`

Latest result: **81 passed, 0 failed** — see `docs/verification.txt`.

### Windows installer and portable ZIP

```sh
python3 scripts/verify-windows.py
# or: python3 scripts/verify-windows.py --installer ... --portable ...
```

This static verifier checks both `.sha256` sidecars, extracts the NSIS installer with 7-Zip, and checks:

- Installer is a valid NSIS-3 Unicode PE executable and embeds a valid uninstaller + MUI plugins
- Required browser, launcher, autoconfig, policies, and pinned uBlock Origin XPI files are present
- `mozilla.cfg`, `defaults/pref/autoconfig.js`, and `distribution/policies.json` byte-match the workspace configs
- All 11 pruned AI/updater/maintenance/crash/default-browser binaries are absent
- `mozilla.cfg` has 168 entries (128 `defaultPref`, 40 `lockPref`) including `ion.threshold=75`; versions report 162.0.2
- Launcher, `firefox.exe`, and `xul.dll` are x86-64 PE files; launcher embeds the profile/flag handling strings
- Portable ZIP has the expected `FireFox Air/` layout, same payload/configs, pinned XPI, and no unsafe paths

Local result: **88 passed, 0 failed** — see `docs/verification-windows.txt`.

Runtime validation is Windows-only and lives in `scripts/smoke-windows.ps1`; the GitHub Actions workflow runs it on `windows-latest`. It was not executed in this Linux environment.

### Known limitations

- Linux automated checks are headless (`--headless --marionette`). Headless rendering of `about:newtab` and `--screenshot` are unreliable in this Linux environment (the same is true of pristine Firefox 162), so visual new-tab / GUI behavior should be checked manually by launching the AppImage on a desktop.
- The earlier staging check of cosmetic (element-hiding) filters did not confirm hiding on a test page because uBO's compressed cache was not introspected; network-level blocking is confirmed by the automated test. Cosmetic filtering uses the same shipped uBO and default+added lists.
- The Windows EXE/portable ZIP were built and statically verified locally, but no native Windows machine was available in this workspace; runtime smoke coverage is wired into `.github/workflows/build-windows.yml` for `windows-latest`.
- Firefox and uBlock Origin are pinned to 162.0.2 and 1.78.2. There are no app or extension updates by design; rebuild with newer pinned URLs/checksums to update.
- None of the artifacts are code-signed. Verify the matching `.sha256` sidecar before use; Windows SmartScreen may warn about the unsigned installer/portable launcher.

## Customizing

- **Allow another extension:** edit `config/policies.json` → `ExtensionSettings["*"].installation_mode`. Options include `"allowed"`, or keep `"blocked"` and add specific IDs with `"installation_mode": "allowed"` or `"force_installed"`. Rebuild afterwards.
- **Change prefs:** edit `config/mozilla.cfg` (`lockPref` to enforce, `defaultPref` to let the user change it in `about:config`) and rebuild the Linux and/or Windows artifact. For more speed/parallelism, raise `dom.ipc.processCount` (for example to 4, or 8 with strict isolation); for maximum RAM savings, lower it to 1 so all ordinary sites share one content process. You can also re-enable `dom.ipc.processPrelaunch.enabled` and `browser.tabs.remote.warmup.enabled` if you prefer faster first-tab startup over lower idle RAM.
- **Change uBO filter lists/settings:** edit `config/policies.json` under `3rdparty.Extensions["uBlock0@raymondhill.net"]` and rebuild. Managed values are re-applied on startup.
- **Change the Windows installer:** edit `packaging/windows/firefox-air.nsi` and/or `packaging/windows/launcher.c`, then rerun `python scripts/build-windows.py` and `python scripts/verify-windows.py`.

## Licensing and trademarks

Firefox is distributed by Mozilla under the Mozilla Public License 2.0; uBlock Origin is by Raymond Hill under GPLv3. This project only repackages their official builds and does not modify their source code beyond removing unused binaries and adding configuration. Firefox and the Firefox logo are trademarks of the Mozilla Foundation; uBlock Origin is a project of its respective author. Custom `firefox-air` icons and launcher/config files in this repository are provided for use with this repack.

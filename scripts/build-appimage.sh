#!/bin/sh
# Build the FireFox Air AppImage from the official Firefox Linux x86_64 tarball
# and the signed uBlock Origin XPI.
#
# Inputs are downloaded into a cache directory when not already present and are
# verified against pinned SHA-256 checksums.
#
# Environment overrides:
#   DOWNLOAD_DIR     cache directory for inputs  (default: ~/.cache/firefox-air-build)
#   FIREFOX_TARBALL  path to firefox-<version>.tar.xz
#   UBO_XPI          path to signed uBlock Origin XPI
#   APPIMAGETOOL     path to appimagetool executable (or AppImage; extracted on demand)
#   BUILD_DIR        scratch build directory     (default: /tmp/ffbuild/build-appimage)
#   OUTPUT_DIR       output directory            (default: <repo>/dist)
#   SKIP_SHA256=1    skip checksum checks of inputs
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
VERSION="162.0.2"
UBO_VERSION="1.78.2"

DOWNLOAD_DIR="${DOWNLOAD_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/firefox-air-build}"
FIREFOX_TARBALL="${FIREFOX_TARBALL:-$DOWNLOAD_DIR/firefox-${VERSION}.tar.xz}"
UBO_XPI="${UBO_XPI:-$DOWNLOAD_DIR/uBlock0_${UBO_VERSION}.firefox.signed.xpi}"
APPIMAGETOOL_FILE="${APPIMAGETOOL_FILE:-$DOWNLOAD_DIR/appimagetool-x86_64.AppImage}"
BUILD_DIR="${BUILD_DIR:-/tmp/ffbuild/build-appimage}"
OUTPUT_DIR="${OUTPUT_DIR:-$ROOT/dist}"
OUT_NAME="FireFox-Air-${VERSION}-x86_64.AppImage"

FIREFOX_URL="https://archive.mozilla.org/pub/firefox/releases/${VERSION}/linux-x86_64/en-US/firefox-${VERSION}.tar.xz"
UBO_URL="https://addons.mozilla.org/firefox/downloads/file/5456990/ublock_origin-${UBO_VERSION}.xpi"
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

FIREFOX_SHA256="3d49013a713e8b3d17782bfc691fc1990f8a29b95c6548b6916b9c7a15106a31"
UBO_SHA256="8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe"
APPIMAGETOOL_SHA256="e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03"

say() { printf '==> %s\n' "$*"; }
die() { printf 'FireFox Air build: %s\n' "$*" >&2; exit 1; }

download() {
    # download <url> <dest>
    url="$1"
    dest="$2"
    mkdir -p "$(dirname "$dest")"
    if [ ! -s "$dest" ]; then
        say "Downloading $url"
        if command -v curl >/dev/null 2>&1; then
            curl -fL --retry 3 --connect-timeout 30 -o "$dest.part" "$url"
        elif command -v wget >/dev/null 2>&1; then
            wget -O "$dest.part" "$url"
        else
            die "curl or wget is required to download $url"
        fi
        mv "$dest.part" "$dest"
    fi
}

verify_sha256() {
    # verify_sha256 <file> <sha256>
    [ "${SKIP_SHA256:-0}" = 1 ] && return 0
    printf '%s  %s\n' "$2" "$1" | sha256sum -c -
}

[ -d "$ROOT/config" ] && [ -d "$ROOT/packaging" ] || die "run this script from a complete FireFox Air checkout"

say "Resolving inputs"
if [ "${FIREFOX_TARBALL#http}" != "$FIREFOX_TARBALL" ]; then
    FIREFOX_URL="$FIREFOX_TARBALL"
    FIREFOX_TARBALL="$DOWNLOAD_DIR/firefox-${VERSION}.tar.xz"
fi
if [ "${UBO_XPI#http}" != "$UBO_XPI" ]; then
    UBO_URL="$UBO_XPI"
    UBO_XPI="$DOWNLOAD_DIR/uBlock0_${UBO_VERSION}.firefox.signed.xpi"
fi
download "$FIREFOX_URL" "$FIREFOX_TARBALL"
download "$UBO_URL" "$UBO_XPI"
verify_sha256 "$FIREFOX_TARBALL" "$FIREFOX_SHA256"
verify_sha256 "$UBO_XPI" "$UBO_SHA256"

if [ -z "${APPIMAGETOOL:-}" ]; then
    for candidate in \
        /tmp/ffbuild/squashfs-root/AppRun \
        "$DOWNLOAD_DIR/appimagetool-extracted/squashfs-root/AppRun" \
        "$(command -v appimagetool 2>/dev/null || true)"
    do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            APPIMAGETOOL="$candidate"
            break
        fi
    done
fi
if [ -z "${APPIMAGETOOL:-}" ]; then
    download "$APPIMAGETOOL_URL" "$APPIMAGETOOL_FILE"
    verify_sha256 "$APPIMAGETOOL_FILE" "$APPIMAGETOOL_SHA256"
    chmod +x "$APPIMAGETOOL_FILE"
    say "Extracting appimagetool"
    rm -rf "$DOWNLOAD_DIR/appimagetool-extracted"
    mkdir -p "$DOWNLOAD_DIR/appimagetool-extracted"
    ( cd "$DOWNLOAD_DIR/appimagetool-extracted" && "$APPIMAGETOOL_FILE" --appimage-extract >/dev/null )
    APPIMAGETOOL="$DOWNLOAD_DIR/appimagetool-extracted/squashfs-root/AppRun"
fi
[ -x "$APPIMAGETOOL" ] || die "appimagetool is not executable: $APPIMAGETOOL"

say "Preparing build directory: $BUILD_DIR"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/extract"
tar -xf "$FIREFOX_TARBALL" -C "$BUILD_DIR/extract"
[ -x "$BUILD_DIR/extract/firefox/firefox" ] || die "unexpected Firefox tarball layout"

APPDIR="$BUILD_DIR/FireFox-Air.AppDir"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/metainfo"
mv "$BUILD_DIR/extract/firefox" "$APPDIR/usr/lib/firefox"
FFDIR="$APPDIR/usr/lib/firefox"
mkdir -p "$FFDIR/distribution/extensions" "$FFDIR/defaults/pref"

say "Pruning AI runtimes and updater/crash helpers"
cd "$FFDIR"
rm -f libonnxruntime.so libmozinference.so \
      pingsender crashreporter crashhelper \
      updater updater.ini update-settings.ini \
      icons/updater.png
rmdir icons 2>/dev/null || true
# gfxtest (44 KB) is intentionally kept: removing it makes headless/first-run
# graphics diagnostics log a harmless but noisy spawn failure.

say "Installing policies, startup prefs and bundled uBlock Origin"
cd "$ROOT"
cp config/policies.json "$FFDIR/distribution/policies.json"
cp config/mozilla.cfg "$FFDIR/mozilla.cfg"
cp config/autoconfig.js "$FFDIR/defaults/pref/autoconfig.js"
cp "$UBO_XPI" "$FFDIR/distribution/extensions/uBlock0@raymondhill.net.xpi"

say "Installing AppRun, desktop entry, icons and metadata"
cp packaging/AppRun "$APPDIR/AppRun"
chmod 755 "$APPDIR/AppRun"
cp packaging/firefox-air.desktop "$APPDIR/firefox-air.desktop"
cp packaging/firefox-air.desktop "$APPDIR/usr/share/applications/firefox-air.desktop"
cp packaging/firefox-air.metainfo.xml "$APPDIR/usr/share/metainfo/firefox-air.metainfo.xml"
cp assets/firefox-air-256.png "$APPDIR/firefox-air.png"
cp assets/firefox-air-256.png "$APPDIR/.DirIcon"
for size in 32 48 64 128 256 512; do
    dir="$APPDIR/usr/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    cp "assets/firefox-air-${size}.png" "$dir/firefox-air.png"
done
# Keep the 512 px variant alongside the root icon for desktop environments that want it.
cp assets/firefox-air-512.png "$APPDIR/firefox-air-512.png"

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$APPDIR/firefox-air.desktop"
fi

# Ensure every file is world-readable and AppRun is world-executable.
chmod -R a+rX "$APPDIR"

say "Packaging AppImage with zstd compression"
mkdir -p "$OUTPUT_DIR"
OUTFILE="$OUTPUT_DIR/$OUT_NAME"
rm -f "$OUTFILE" "$OUTFILE.sha256" "$OUTFILE.zsync"
cd "$OUTPUT_DIR"
ARCH=x86_64 "$APPIMAGETOOL" --no-appstream --comp zstd "$APPDIR" "$OUTFILE"
( cd "$OUTPUT_DIR" && sha256sum "$OUT_NAME" > "$OUT_NAME.sha256" )

say "Done"
ls -lh "$OUTFILE" "$OUTFILE.sha256"
cat "$OUTFILE.sha256"

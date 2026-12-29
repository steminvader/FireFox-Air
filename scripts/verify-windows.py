#!/usr/bin/env python3
"""Static verification of the FireFox Air Windows installer and portable ZIP.

This checks the built artifacts without running Windows: it verifies checksums,
extracts the NSIS installer with 7-Zip, checks the assembled browser tree,
configs, pinned uBlock Origin XPI, removed AI/updater/crash binaries, and PE
architectures. Runtime launch behavior is covered by scripts/smoke-windows.ps1
on a Windows runner.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "162.0.2"
UBO_SHA256 = "8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe"

INSTALLER_NAME = f"FireFox-Air-{VERSION}-win64-setup.exe"
PORTABLE_NAME = f"FireFox-Air-{VERSION}-win64-portable.zip"
PORTABLE_PREFIX = "FireFox Air/"

REQUIRED_FILES = [
    "FireFox Air.exe",
    "firefox.exe",
    "xul.dll",
    "application.ini",
    "platform.ini",
    "omni.ja",
    "browser/omni.ja",
    "defaults/pref/autoconfig.js",
    "defaults/pref/channel-prefs.js",
    "mozilla.cfg",
    "distribution/policies.json",
    "distribution/extensions/uBlock0@raymondhill.net.xpi",
]

PRUNED_FILES = [
    "onnxruntime.dll",
    "mozinference.dll",
    "pingsender.exe",
    "crashreporter.exe",
    "crashhelper.exe",
    "updater.exe",
    "updater.ini",
    "update-settings.ini",
    "maintenanceservice.exe",
    "maintenanceservice_installer.exe",
    "default-browser-agent.exe",
]

CONFIG_FILES = [
    ("mozilla.cfg", "config/mozilla.cfg"),
    ("defaults/pref/autoconfig.js", "config/autoconfig.js"),
    ("distribution/policies.json", "config/policies.json"),
]

LAUNCHER_STRINGS = [
    "FIREFOX_AIR_PROFILE_DIR",
    "MOZ_CRASHREPORTER_DISABLE",
    "firefox.exe",
    "--profile",
    "--ProfileManager",
    "--version",
    "FireFox Air",
]

passed = 0
failed = 0
lines: list[str] = []


def out(text: str = "") -> None:
    print(text, flush=True)
    lines.append(text)


def check(condition: bool, message: str, detail: str = "") -> bool:
    global passed, failed
    if condition:
        passed += 1
        out(f"PASS  {message}")
    else:
        failed += 1
        suffix = f" ({detail})" if detail else ""
        out(f"FAIL  {message}{suffix}")
    return condition


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pe_info(data: bytes) -> dict | None:
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
        return None
    machine = struct.unpack_from("<H", data, e_lfanew + 4)[0]
    opt_magic = struct.unpack_from("<H", data, e_lfanew + 24)[0]
    return {"machine": machine, "pe32plus": opt_magic == 0x20B}


def find_sevenzip() -> Path:
    override = os.environ.get("SEVENZIP")
    if override:
        p = Path(override).expanduser()
        if p.is_file():
            return p
        raise RuntimeError(f"SEVENZIP points to a missing file: {p}")
    for name in ("7z", "7zz", "7za"):
        found = shutil.which(name)
        if found:
            return Path(found)
    extra = [
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
        Path.home() / ".cache" / "firefox-air-build" / "7z-linux" / "7zz",
        ROOT / "7z-linux" / "7zz",
    ]
    for p in extra:
        if p.is_file():
            return p
    raise RuntimeError("7-Zip not found; set SEVENZIP=/path/to/7z")


def check_sidecar(path: Path) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    if not check(sidecar.is_file(), f"{sidecar.name} exists"):
        return
    parts = sidecar.read_text(encoding="utf-8").strip().split("  ", 1)
    ok = len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]) is not None
    check(ok, f"{sidecar.name} has the expected sha256sum format")
    if ok:
        actual = sha256_file(path)
        check(
            parts[0] == actual and parts[1] == path.name,
            f"{path.name} matches its SHA-256 sidecar",
            f"expected {parts[0]} / {parts[1]}, got {actual} / {path.name}",
        )


def check_payload_accessors(get_bytes, exists, label: str) -> None:
    for rel in REQUIRED_FILES:
        check(exists(rel), f"{label} contains {rel}")
    for rel in PRUNED_FILES:
        check(not exists(rel), f"{label} omits {rel}")

    for rel, src_rel in CONFIG_FILES:
        if not exists(rel):
            continue
        src = ROOT / src_rel
        check(
            src.is_file() and sha256_bytes(get_bytes(rel)) == sha256_file(src),
            f"{label} {rel} matches workspace {src_rel}",
        )

    xpi_rel = "distribution/extensions/uBlock0@raymondhill.net.xpi"
    if exists(xpi_rel):
        check(
            sha256_bytes(get_bytes(xpi_rel)) == UBO_SHA256,
            f"{label} embeds the pinned signed uBlock Origin 1.78.2 XPI",
        )

    for ini in ("application.ini", "platform.ini"):
        if exists(ini):
            text = get_bytes(ini).decode("utf-8", "replace")
            check(VERSION in text, f"{label} {ini} reports version {VERSION}")

    if exists("mozilla.cfg"):
        text = get_bytes("mozilla.cfg").decode("utf-8", "replace")
        default_n = len(re.findall(r"^defaultPref\(", text, re.M))
        lock_n = len(re.findall(r"^lockPref\(", text, re.M))
        check(
            (default_n, lock_n) == (128, 40),
            f"{label} mozilla.cfg has 128 defaultPref and 40 lockPref entries",
            f"got {default_n} defaultPref / {lock_n} lockPref",
        )
        check(
            'defaultPref("javascript.options.ion.threshold", 75);' in text,
            f"{label} mozilla.cfg includes overridable ion.threshold=75",
        )

    for rel, desc in [
        ("FireFox Air.exe", "launcher"),
        ("firefox.exe", "firefox.exe"),
        ("xul.dll", "xul.dll"),
    ]:
        if not exists(rel):
            continue
        info = pe_info(get_bytes(rel))
        check(
            info is not None and info["machine"] == 0x8664 and info["pe32plus"],
            f"{label} {desc} is an x86-64 PE executable/DLL",
            f"pe={info}",
        )

    if exists("FireFox Air.exe"):
        launcher = get_bytes("FireFox Air.exe")
        missing = [s for s in LAUNCHER_STRINGS if s.encode("utf-16le") not in launcher]
        check(
            not missing,
            f"{label} launcher embeds profile/flag handling strings",
            f"missing {missing}",
        )


def verify_installer(installer: Path, sevenzip: Path) -> None:
    out("\n== Windows installer EXE ==")
    if not check(installer.is_file(), f"{installer.name} exists"):
        return
    out(f"      size: {installer.stat().st_size} bytes")
    out(f"      sha256: {sha256_file(installer)}")
    check_sidecar(installer)
    raw = installer.read_bytes()
    info = pe_info(raw)
    check(info is not None, "installer is a PE executable")
    if info:
        check(info["machine"] == 0x14C, "installer uses the 32-bit NSIS bootstrap stub")

    with tempfile.TemporaryDirectory(prefix="ffa-win-verify-") as tmp:
        extract_dir = Path(tmp)
        proc = subprocess.run(
            [str(sevenzip), "x", "-y", f"-o{extract_dir}", str(installer)],
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if not check(proc.returncode == 0, "7-Zip extracts the NSIS installer"):
            out(proc.stdout[-1500:])
            return
        check(
            "Type = Nsis" in proc.stdout and "SubType = NSIS-3 Unicode" in proc.stdout,
            "installer reports as NSIS-3 Unicode",
        )

        def get_bytes(rel: str) -> bytes:
            return (extract_dir / rel).read_bytes()

        def exists(rel: str) -> bool:
            return (extract_dir / rel).is_file()

        check_payload_accessors(get_bytes, exists, "installer")
        check(
            (extract_dir / "$PLUGINSDIR").is_dir(),
            "installer includes MUI plugin payload",
        )
        check(
            (extract_dir / "uninstall.exe").is_file(),
            "installer embeds the generated uninstaller",
        )
        if (extract_dir / "uninstall.exe").is_file():
            uninst_info = pe_info((extract_dir / "uninstall.exe").read_bytes())
            check(
                uninst_info is not None and uninst_info["machine"] == 0x14C,
                "embedded uninstaller is a valid NSIS PE executable",
            )


def verify_portable(portable: Path) -> None:
    out("\n== Portable ZIP ==")
    if not check(portable.is_file(), f"{portable.name} exists"):
        return
    out(f"      size: {portable.stat().st_size} bytes")
    out(f"      sha256: {sha256_file(portable)}")
    check_sidecar(portable)
    try:
        zf = zipfile.ZipFile(portable)
    except zipfile.BadZipFile as exc:
        check(False, "portable artifact is a valid ZIP", str(exc))
        return
    with zf:
        names = set(zf.namelist())
        check(bool(names), "portable ZIP is non-empty")
        check(
            all(n.startswith(PORTABLE_PREFIX) for n in names),
            "portable ZIP entries live under the 'FireFox Air/' folder",
        )
        check(
            all(".." not in n.split("/") and not n.startswith("/") for n in names),
            "portable ZIP has no unsafe paths",
        )

        def get_bytes(rel: str) -> bytes:
            return zf.read(PORTABLE_PREFIX + rel)

        def exists(rel: str) -> bool:
            return PORTABLE_PREFIX + rel in names

        check_payload_accessors(get_bytes, exists, "portable ZIP")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--installer", type=Path, default=ROOT / "dist" / INSTALLER_NAME)
    parser.add_argument("--portable", type=Path, default=ROOT / "dist" / PORTABLE_NAME)
    parser.add_argument("--no-portable", action="store_true", help="skip portable ZIP checks")
    parser.add_argument("--write-report", type=Path, help="also write output to this file")
    args = parser.parse_args()

    out("FireFox Air Windows verification")
    out(f"Version: {VERSION}")
    sevenzip = find_sevenzip()
    out(f"7-Zip: {sevenzip}")

    verify_installer(args.installer, sevenzip)
    if not args.no_portable:
        verify_portable(args.portable)

    out("")
    out(f"Result: {passed} passed, {failed} failed")
    if args.write_report:
        args.write_report.parent.mkdir(parents=True, exist_ok=True)
        args.write_report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"verify-windows: error: {exc}", file=sys.stderr)
        sys.exit(2)

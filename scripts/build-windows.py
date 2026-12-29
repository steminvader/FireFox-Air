#!/usr/bin/env python3
"""Build the FireFox Air Windows x64 installer EXE and portable ZIP.

Inputs are downloaded into a cache directory when not already present and are
verified against pinned SHA-256 checksums.

Works on Windows (MSVC + NSIS + 7-Zip) and on Linux (Zig + LLVM rc/cvtres +
NSIS + 7-Zip) for local cross-builds.

Environment overrides:
  DOWNLOAD_DIR      cache directory for inputs        (default: ~/.cache/firefox-air-build)
  FIREFOX_SETUP     path to Firefox Setup 162.0.2.exe
  UBO_XPI           path to the signed uBlock Origin XPI
  BUILD_DIR         scratch build directory            (default: /tmp/ffbuild/build-windows)
  OUTPUT_DIR        output directory                   (default: <repo>/dist)
  SEVENZIP          path to 7z/7zz/7za
  MAKENSIS          path to makensis/makensis.exe
  ZIG               path to zig (for non-Windows launcher builds)
  FIREFOX_AIR_CC    auto | msvc | zig                  (default: auto)
  SKIP_SHA256=1     skip checksum checks of inputs
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "162.0.2"
UBO_VERSION = "1.78.2"

FIREFOX_URL = (
    "https://archive.mozilla.org/pub/firefox/releases/"
    f"{VERSION}/win64/en-US/Firefox%20Setup%20{VERSION}.exe"
)
FIREFOX_SHA256 = "5c5920bc40f1bc130adfefa1a97ccf39153f9fac7ebcacbb40788f605a7d7b93"
UBO_URL = (
    "https://addons.mozilla.org/firefox/downloads/file/5456990/"
    f"ublock_origin-{UBO_VERSION}.xpi"
)
UBO_SHA256 = "8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe"

OUT_NAME = f"FireFox-Air-{VERSION}-win64-setup.exe"
ZIP_NAME = f"FireFox-Air-{VERSION}-win64-portable.zip"

PRUNED_FILES = [
    # AI / local inference runtimes
    "onnxruntime.dll",
    "mozinference.dll",
    # Crash reporting / telemetry pings
    "pingsender.exe",
    "crashreporter.exe",
    "crashhelper.exe",
    # Updater and maintenance service
    "updater.exe",
    "updater.ini",
    "update-settings.ini",
    "maintenanceservice.exe",
    "maintenanceservice_installer.exe",
    # Default-browser helper agent
    "default-browser-agent.exe",
]


class BuildError(RuntimeError):
    pass


def say(message: str) -> None:
    print(f"==> {message}", flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, expected: str) -> None:
    if os.environ.get("SKIP_SHA256") == "1":
        say(f"Skipping checksum for {path.name} (SKIP_SHA256=1)")
        return
    actual = sha256_file(path)
    if actual != expected:
        raise BuildError(
            f"SHA-256 mismatch for {path}:\n  expected {expected}\n  got      {actual}"
        )
    say(f"Verified {path.name}")


def download(url: str, dest: Path, sha256: str) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    for attempt in range(1, 4):
        say(f"Downloading {url} (attempt {attempt}/3)")
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "FireFox-Air-Windows-Build/1.0"}
            )
            with urllib.request.urlopen(req, timeout=90) as resp, part.open("wb") as out:
                shutil.copyfileobj(resp, out, length=1024 * 1024)
            if sha256_file(part) != sha256:
                raise BuildError("downloaded file failed checksum")
            os.replace(part, dest)
            return
        except Exception as exc:  # network or checksum error; retry
            last_error = exc
            try:
                part.unlink()
            except FileNotFoundError:
                pass
            if isinstance(exc, BuildError):
                break
            if attempt < 3:
                time.sleep(2)
    raise BuildError(f"failed to download {url}: {last_error}")


def find_tool(env_name: str, names: list[str], extra: list[Path]) -> Path | None:
    override = os.environ.get(env_name)
    if override:
        p = Path(override).expanduser()
        if not p.is_file():
            raise BuildError(f"{env_name} points to a missing file: {p}")
        return p
    for name in names:
        found = shutil.which(name)
        if found:
            return Path(found)
    for p in extra:
        if p.is_file():
            return p
    return None


def find_sevenzip(download_dir: Path) -> Path:
    extra = [
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
        download_dir / "7z-linux" / "7zz",
        ROOT / "7z-linux" / "7zz",
    ]
    tool = find_tool("SEVENZIP", ["7z", "7zz", "7za"], extra)
    if not tool:
        raise BuildError("7-Zip not found; install 7-Zip or set SEVENZIP=/path/to/7z")
    return tool


def find_makensis(download_dir: Path) -> tuple[Path, dict[str, str]]:
    extra = [
        Path(r"C:\Program Files (x86)\NSIS\makensis.exe"),
        Path(r"C:\Program Files\NSIS\makensis.exe"),
        download_dir / "toolchain" / "nsis" / "usr" / "bin" / "makensis",
    ]
    tool = find_tool("MAKENSIS", ["makensis"], extra)
    if not tool:
        raise BuildError("NSIS not found; install NSIS 3 or set MAKENSIS=/path/to/makensis")
    env = os.environ.copy()
    share = tool.resolve().parent.parent / "share" / "nsis"
    if "NSISDIR" not in env and (share / "Stubs").is_dir():
        env["NSISDIR"] = str(share)
    return tool, env


def find_zig(download_dir: Path) -> Path | None:
    extra = [
        download_dir / "toolchain" / "zig" / "zig",
        Path.home() / ".cache" / "firefox-air-build" / "toolchain" / "zig" / "zig",
    ]
    return find_tool("ZIG", ["zig"], extra)


def run_checked(
    cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if proc.returncode != 0:
        raise BuildError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout.strip()}"
        )
    return proc


def find_vcvars64() -> Path | None:
    candidates: list[Path] = []
    vswhere = Path(
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    ) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.is_file():
        try:
            out = subprocess.check_output(
                [
                    str(vswhere),
                    "-latest",
                    "-products",
                    "*",
                    "-requires",
                    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                    "-property",
                    "installationPath",
                ],
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            ).strip()
            if out:
                candidates.append(Path(out) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat")
        except Exception:
            pass
    for base in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
    ):
        for edition in ("Enterprise", "Professional", "Community", "BuildTools"):
            candidates.append(
                base / "Microsoft Visual Studio" / "2022" / edition
                / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            )
    for p in candidates:
        if p.is_file():
            return p
    return None


def compile_launcher_msvc(launcher_dir: Path, out_exe: Path) -> None:
    vcvars = find_vcvars64()
    if not vcvars:
        raise BuildError("Visual Studio C++ build tools (vcvars64.bat) not found")
    bat = launcher_dir / "build-launcher.bat"
    bat.write_text(
        "@echo off\r\n"
        f'call "{vcvars}" >nul\r\n'
        "if errorlevel 1 exit /b 1\r\n"
        'rc /nologo /fo "launcher.res" "launcher.rc"\r\n'
        "if errorlevel 1 exit /b 1\r\n"
        'cl /nologo /O2 /GS /W4 /utf-8 /DUNICODE /D_UNICODE /c "launcher.c" /Fo"launcher.obj"\r\n'
        "if errorlevel 1 exit /b 1\r\n"
        'link /nologo /SUBSYSTEM:WINDOWS /ENTRY:wWinMainCRTStartup /OUT:"FireFox Air.exe" '
        '"launcher.obj" "launcher.res" shell32.lib user32.lib\r\n'
        "if errorlevel 1 exit /b 1\r\n",
        encoding="utf-8",
    )
    proc = run_checked(["cmd.exe", "/d", "/c", "build-launcher.bat"], cwd=launcher_dir)
    built = launcher_dir / "FireFox Air.exe"
    if not built.is_file():
        raise BuildError(f"MSVC did not produce launcher:\n{proc.stdout}")
    shutil.copy2(built, out_exe)
    say("Built Windows launcher with MSVC")


def compile_launcher_zig(launcher_dir: Path, out_exe: Path, download_dir: Path) -> None:
    zig = find_zig(download_dir)
    if not zig:
        raise BuildError("zig not found; install zig or set ZIG=/path/to/zig")
    res_obj: Path | None = None
    llvm_rc = shutil.which("llvm-rc")
    llvm_cvtres = shutil.which("llvm-cvtres")
    if llvm_rc and llvm_cvtres:
        res = launcher_dir / "launcher.res"
        res_obj = launcher_dir / "launcher_res.o"
        run_checked([llvm_rc, "/fo", str(res), "launcher.rc"], cwd=launcher_dir)
        run_checked(
            [llvm_cvtres, "/machine:x64", f"/out:{res_obj}", str(res)],
            cwd=launcher_dir,
        )
    else:
        say("llvm-rc/llvm-cvtres not found; building launcher without embedded icon/version resource")
    cmd = [
        str(zig),
        "cc",
        "-target",
        "x86_64-windows-gnu",
        "-O2",
        "-municode",
        "-Wl,--subsystem,windows",
        "-Wall",
        "-Wextra",
        "-o",
        str(out_exe),
        "launcher.c",
    ]
    if res_obj:
        cmd.append(str(res_obj))
    cmd += ["-lshell32", "-luser32"]
    run_checked(cmd, cwd=launcher_dir)
    if not out_exe.is_file():
        raise BuildError("zig did not produce the Windows launcher")
    say("Built Windows launcher with Zig")


def compile_launcher(build_dir: Path, download_dir: Path) -> Path:
    launcher_dir = build_dir / "launcher"
    launcher_dir.mkdir(parents=True, exist_ok=True)
    src_dir = ROOT / "packaging" / "windows"
    for name in ("launcher.c", "launcher.rc", "firefox-air.ico"):
        shutil.copy2(src_dir / name, launcher_dir / name)
    out_dir = build_dir / "launcher-out"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_exe = out_dir / "FireFox Air.exe"

    choice = os.environ.get("FIREFOX_AIR_CC", "auto").strip().lower()
    if choice not in ("auto", "msvc", "zig"):
        raise BuildError("FIREFOX_AIR_CC must be auto, msvc, or zig")
    is_windows = platform.system() == "Windows"

    if choice == "msvc" or (choice == "auto" and is_windows and find_vcvars64()):
        compile_launcher_msvc(launcher_dir, out_exe)
    else:
        if choice == "msvc":
            raise BuildError("FIREFOX_AIR_CC=msvc requested but MSVC was not found")
        compile_launcher_zig(launcher_dir, out_exe, download_dir)
    return out_exe


def stage_browser(build_dir: Path, download_dir: Path, setup_exe: Path, ubo_xpi: Path,
                  launcher_exe: Path) -> Path:
    extract_dir = build_dir / "extract"
    stage_dir = build_dir / "FireFox-Air-win64"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    extract_dir.mkdir(parents=True)

    sevenzip = find_sevenzip(download_dir)
    say("Extracting official Firefox installer payload")
    run_checked([str(sevenzip), "x", "-y", f"-o{extract_dir}", str(setup_exe)])
    core = extract_dir / "core"
    if not (core / "firefox.exe").is_file() or not (core / "xul.dll").is_file():
        raise BuildError("unexpected Firefox installer payload (core/firefox.exe missing)")

    shutil.move(str(core), str(stage_dir))
    shutil.rmtree(extract_dir, ignore_errors=True)

    say("Pruning AI runtimes, updater, maintenance and crash helpers")
    for rel in PRUNED_FILES:
        (stage_dir / rel).unlink(missing_ok=True)

    say("Installing policies, startup prefs and bundled uBlock Origin")
    shutil.copy2(ROOT / "config" / "mozilla.cfg", stage_dir / "mozilla.cfg")
    (stage_dir / "defaults" / "pref").mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        ROOT / "config" / "autoconfig.js",
        stage_dir / "defaults" / "pref" / "autoconfig.js",
    )
    (stage_dir / "distribution" / "extensions").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "config" / "policies.json", stage_dir / "distribution" / "policies.json")
    shutil.copy2(
        ubo_xpi,
        stage_dir / "distribution" / "extensions" / "uBlock0@raymondhill.net.xpi",
    )

    say("Installing FireFox Air launcher")
    shutil.copy2(launcher_exe, stage_dir / "FireFox Air.exe")
    return stage_dir


def build_installer(stage_dir: Path, out_file: Path, download_dir: Path) -> None:
    makensis, env = find_makensis(download_dir)
    nsi = ROOT / "packaging" / "windows" / "firefox-air.nsi"
    icon = ROOT / "packaging" / "windows" / "firefox-air.ico"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.unlink(missing_ok=True)
    say("Packaging NSIS installer (solid LZMA)")
    define = "/D" if platform.system() == "Windows" else "-D"
    cmd = [
        str(makensis),
        f"{define}VERSION={VERSION}",
        f"{define}STAGE_DIR={stage_dir}",
        f"{define}OUTFILE={out_file}",
        f"{define}ICONFILE={icon}",
        str(nsi),
    ]
    proc = subprocess.run(
        cmd,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if proc.returncode != 0:
        tail = "\n".join(proc.stdout.splitlines()[-40:])
        raise BuildError(f"makensis failed ({proc.returncode}):\n{tail}")
    if not out_file.is_file() or out_file.stat().st_size == 0:
        raise BuildError("makensis did not produce an installer EXE")
    say(f"Installer written: {out_file} ({out_file.stat().st_size} bytes)")


def build_portable_zip(stage_dir: Path, zip_file: Path) -> None:
    zip_file.parent.mkdir(parents=True, exist_ok=True)
    zip_file.unlink(missing_ok=True)
    say("Packaging portable ZIP")
    root_name = "FireFox Air"
    files = sorted(p for p in stage_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                         allowZip64=True) as zf:
        for path in files:
            rel = path.relative_to(stage_dir).as_posix()
            zf.write(path, f"{root_name}/{rel}")
    say(f"Portable ZIP written: {zip_file} ({zip_file.stat().st_size} bytes)")


def write_sidecar(path: Path) -> str:
    digest = sha256_file(path)
    sidecar = path.with_name(path.name + ".sha256")
    sidecar.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--no-portable", action="store_true", help="skip building the portable ZIP"
    )
    args = parser.parse_args()

    download_dir = Path(
        os.environ.get(
            "DOWNLOAD_DIR",
            str(Path.home() / ".cache" / "firefox-air-build"),
        )
    ).expanduser()
    build_dir = Path(
        os.environ.get(
            "BUILD_DIR",
            "/tmp/ffbuild/build-windows"
            if platform.system() != "Windows"
            else str(Path(tempfile.gettempdir()) / "ffbuild" / "build-windows"),
        )
    )
    output_dir = Path(os.environ.get("OUTPUT_DIR", str(ROOT / "dist"))).expanduser()

    if not (ROOT / "config" / "mozilla.cfg").is_file() or not (
        ROOT / "packaging" / "windows" / "firefox-air.nsi"
    ).is_file():
        raise BuildError("run this script from a complete FireFox Air checkout")

    setup_exe = Path(
        os.environ.get(
            "FIREFOX_SETUP",
            str(download_dir / f"firefox-{VERSION}-win64-setup.exe"),
        )
    ).expanduser()
    ubo_xpi = Path(
        os.environ.get(
            "UBO_XPI",
            str(download_dir / f"uBlock0_{UBO_VERSION}.firefox.signed.xpi"),
        )
    ).expanduser()

    say("Resolving inputs")
    download_dir.mkdir(parents=True, exist_ok=True)
    download(FIREFOX_URL, setup_exe, FIREFOX_SHA256)
    download(UBO_URL, ubo_xpi, UBO_SHA256)
    verify_sha256(setup_exe, FIREFOX_SHA256)
    verify_sha256(ubo_xpi, UBO_SHA256)

    say(f"Preparing build directory: {build_dir}")
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True)

    launcher_exe = compile_launcher(build_dir, download_dir)
    stage_dir = stage_browser(build_dir, download_dir, setup_exe, ubo_xpi, launcher_exe)

    out_exe = output_dir / OUT_NAME
    build_installer(stage_dir, out_exe, download_dir)
    digest = write_sidecar(out_exe)

    outputs = [(out_exe, digest)]
    if not args.no_portable:
        out_zip = output_dir / ZIP_NAME
        build_portable_zip(stage_dir, out_zip)
        outputs.append((out_zip, write_sidecar(out_zip)))

    say("Done")
    for path, hash_value in outputs:
        print(f"{path.stat().st_size:>12} bytes  {path}")
        print(f"{hash_value}  {path.name}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as exc:
        print(f"FireFox Air Windows build: error: {exc}", file=sys.stderr)
        sys.exit(1)

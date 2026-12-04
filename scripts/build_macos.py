#!/usr/bin/env python3
"""Build a self-contained Apple Silicon app and drag-to-install disk image."""
import argparse
import builtins
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.0"


def run(*args):
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT)


def verify_minimum_system(app):
    """Do not advertise macOS 14 while bundling newer host-built libraries."""
    checked = 0
    for path in app.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            magic = stream.read(4)
        if magic not in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
            continue
        result = subprocess.run(["vtool", "-show-build", str(path)], capture_output=True, text=True, check=True)
        versions = re.findall(r"^\s*minos\s+(\d+(?:\.\d+)+)", result.stdout, re.MULTILINE)
        if "LC_VERSION_MIN_MACOSX" in result.stdout:
            versions += re.findall(r"LC_VERSION_MIN_MACOSX[\s\S]*?\bversion\s+(\d+(?:\.\d+)+)", result.stdout)
        for version in versions:
            parts = tuple(int(v) for v in version.split("."))
            if parts[:2] > (14, 0):
                raise SystemExit(f"{path.name} requires macOS {version}; use a Python runtime built for macOS 14 or earlier (for example uv-managed Python).")
        checked += 1
    print(f"Verified macOS 14 deployment compatibility for {checked} Mach-O files")


def copy_licenses(destination):
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "LICENSE", destination / "Liuxiang-MIT.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", destination / "THIRD_PARTY_NOTICES.md")
    shutil.copytree(ROOT / "licenses/python-runtime", destination / "python-runtime", dirs_exist_ok=True)
    builtins.license._Printer__setup()
    (destination / "Python-LICENSE.txt").write_text("\n".join(builtins.license._Printer__lines))
    for package in ("pyinstaller", "tzdata"):
        distribution = importlib.metadata.distribution(package)
        for file in distribution.files or []:
            if any(part.upper().startswith(("LICENSE", "COPYING")) for part in file.parts):
                source = Path(distribution.locate_file(file))
                if source.is_file():
                    shutil.copy2(source, destination / (package + "-" + "-".join(file.parts[-2:])))
    # Homebrew Python links these libraries. Official python.org builds ship their
    # own notices in the Python runtime license; retain local library notices too.
    for formula, names in {"openssl@3": ["LICENSE.txt"], "xz": ["COPYING", "COPYING.0BSD"]}.items():
        for name in names:
            source = Path("/opt/homebrew/opt") / formula / name
            if source.is_file():
                shutil.copy2(source, destination / f"{formula}-{name}")
    # uv / python-build-standalone distributions retain dependency notices here.
    for directory in (Path(sys.base_prefix) / "licenses", Path(sys.base_prefix) / "share/licenses"):
        if directory.is_dir():
            shutil.copytree(directory, destination / "python-runtime", dirs_exist_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, default=ROOT / "build")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--skip-freeze", action="store_true", help="Reuse the existing frozen backend")
    args = parser.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("This release builder requires an Apple Silicon Mac.")
    work, output = args.work_dir.resolve(), args.output_dir.resolve()
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    frozen = work / "frozen"
    if not args.skip_freeze:
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "flowmeter-core",
            "--distpath", frozen, "--workpath", work / "pyinstaller", "--specpath", work,
            "--target-arch", "arm64", "--add-data", str(ROOT / "static") + ":static",
            "--collect-data", "tzdata", "--hidden-import", "tzdata", ROOT / "meter.py")
    app = output / "流向.app"
    if app.exists():
        shutil.rmtree(app)
    contents = app / "Contents"
    resources = contents / "Resources"
    (contents / "MacOS").mkdir(parents=True)
    resources.mkdir()
    shutil.copy2(ROOT / "macos/Info.plist", contents / "Info.plist")
    shutil.copytree(frozen / "flowmeter-core", resources / "backend", symlinks=True)
    copy_licenses(resources / "Licenses")
    run("swiftc", "-swift-version", "5", "-O", "-target", "arm64-apple-macos14.0", "-framework", "AppKit", "-framework", "WebKit", "-framework", "ServiceManagement", ROOT / "macos/App.swift", "-o", contents / "MacOS/FlowMeter")
    iconset = work / "AppIcon.iconset"
    run("swift", ROOT / "scripts/make_icon.swift", iconset)
    run("iconutil", "-c", "icns", iconset, "-o", resources / "AppIcon.icns")
    verify_minimum_system(app)
    # Local ad-hoc signature. A Developer ID signature and notarization are a
    # separate release step; this builder never pretends to provide either.
    run("codesign", "--force", "--deep", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", "--verbose=2", app)
    staging = work / "dmg-stage"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    run("ditto", app, staging / app.name)
    (staging / "Applications").symlink_to("/Applications", target_is_directory=True)
    (staging / "安装说明.txt").write_text(
        "流向 1.0.0 — 代理流量账本\n\n"
        "1. 将「流向.app」拖入「Applications」。\n"
        "2. 在应用程序里打开「流向」。\n"
        "3. 点击屏幕右上角的双箭头图标查看用量。\n"
        "4. 点齿轮可设置登录启动、显示速率或退出采集。\n\n"
        "需要 Apple Silicon、macOS 14 或更新版本，以及正在运行的 Clash Verge / Mihomo。\n"
        "已包含 Python 运行时，无需额外安装。\n\n"
        "本版本尚未经过 Apple 公证。若系统拦截，确认来源后，在「系统设置 → 隐私与安全性」中选择「仍要打开」。\n"
        "MIT 是开源许可证，不是 Apple 开发者签名证书。\n\n"
        "数据保存在 ~/Library/Application Support/FlowMeter/，只在本机处理。\n"
        "GitHub: https://github.com/a523959108-rgb/liuxiang\n", encoding="utf-8")
    dmg = output / f"Liuxiang-{VERSION}-macOS-arm64.dmg"
    run("hdiutil", "create", "-volname", "流向", "-srcfolder", staging, "-ov", "-format", "UDZO", dmg)
    checksum = hashlib.sha256(dmg.read_bytes()).hexdigest()
    (output / "SHA256SUMS.txt").write_text(f"{checksum}  {dmg.name}\n")
    (work / "build-info.json").write_text(json.dumps({"version": VERSION, "architecture": "arm64", "python": platform.python_version(), "pyinstaller": importlib.metadata.version("pyinstaller"), "dmg": dmg.name, "sha256": checksum}, indent=2))
    print(f"Built: {dmg}")


if __name__ == "__main__":
    main()

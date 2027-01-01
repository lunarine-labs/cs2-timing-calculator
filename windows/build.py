"""Package a clean Windows checkout. No map files, recordings or project history."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = "CS2-Timing-Paper-1.0.2-win64"
PYTHON = "3.12.13"


def dependencies(folder: Path, lock: str) -> dict[str, str]:
    expected = dict(
        line.split("==") for line in (ROOT / "windows" / lock).read_text("utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )
    actual = {pkg.name: pkg.version for pkg in importlib.metadata.distributions(path=[str(folder)])}
    if {k.lower(): v for k, v in actual.items()} != {k.lower(): v for k, v in expected.items()}:
        raise ValueError(f"Use an empty target and the pinned versions in windows/{lock}.")
    return expected


def copy_runtime(src: Path, dest: Path, *, stdlib: bool = False) -> None:
    skip = {"__pycache__", "test", "tests", "benchmarks", "bin", ".lock", "share", "scripts"}
    if stdlib:
        skip |= {"site-packages", "venv", "tkinter", "turtledemo", "ensurepip", "idlelib", "macholib"}
    omit = {"direct_url.json", "REQUESTED", "INSTALLER", "RECORD", "sitecustomize.py", "usercustomize.py"}
    dev_suffixes = {
        ".pyc", ".pyo", ".bat", ".cmd", ".ps1", ".sh", ".exe", ".pdb", ".pth", ".lib", ".exp",
        ".h", ".hpp", ".c", ".cc", ".cpp", ".f90", ".f", ".pyx", ".pxd", ".pxi", ".pyf",
    }
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if not path.is_file() or set(rel.parts) & skip:
            continue
        if path.name in omit or path.suffix.lower() in dev_suffixes:
            continue
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {rel}")
        (dest / rel).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, dest / rel)


def build(parent: Path, core: Path, demo: Path) -> Path:
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64") or platform.python_version() != PYTHON:
        raise ValueError(f"Use CPython {PYTHON} on Windows x64.")
    packages = dependencies(core, "requirements.txt")
    extra = dependencies(demo, "demo-requirements.txt")
    out = parent / PRODUCT
    archive = parent / (PRODUCT + ".zip")
    if archive.exists() or out.exists():
        raise FileExistsError("Provide a fresh output directory.")
    runtime = out / "runtime"
    runtime.mkdir(parents=True)
    home = Path(sys.base_prefix)
    for name in ["python.exe", "python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]:
        shutil.copyfile(home / name, runtime / name)
    for part in ["DLLs", "Lib"]:
        copy_runtime(home / part, runtime / part, stdlib=True)
    (runtime / "python312._pth").write_bytes(b"Lib\r\nDLLs\r\nLib/site-packages\r\n")
    site = runtime / "Lib/site-packages"
    copy_runtime(core, site)
    copy_runtime(demo, out / "demo_lib")

    engine = ROOT / "src/cs2_timing"
    for pattern in ("*.py", "map_assets.json", "atlas/*.py", "atlas/*.json", "geometry/*.py",
                    "geometry/reference/*.npz", "geometry/reference/*.json", "physics/*.py"):
        for file in engine.glob(pattern):
            target = site / file.relative_to(ROOT / "src")
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, target)
    for asset in ("configs/weapons.yaml", "data/atlas/timing_param_bank.json"):
        target = site / "cs2_timing/_assets" / asset
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / asset, target)
    for pattern in ("calculator_demo/*.py", "calculator_ui/server.py", "calculator_ui/web/*.html",
                    "calculator_ui/web/*.js", "calculator_ui/web/*.css", "calculator_ui/web/*.svg",
                    "calculator_ui/web/*.webp",
                    "LICENSE", "THIRD_PARTY.md", "licenses/*.txt"):
        for file in ROOT.glob(pattern):
            target = out / file.relative_to(ROOT)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, target)
    for name in ("cs2calc.cmd", "cs2demo.cmd", "prepare-maps.cmd"):
        shutil.copyfile(ROOT / "windows" / name, out / name)
    for src, dest in [
        ("windows/portable.md", "README.md"), ("calculator_ui/usage.md", "界面使用说明.md"),
        ("calculator_demo/usage.md", "Demo 使用说明.md"), ("docs/commands.md", "命令行参考.md"),
    ]:
        shutil.copyfile(ROOT / src, out / dest)
    meta = json.loads((engine / "map_assets.json").read_bytes())
    versions = {"product": "1.0.2", "engine": "1.0.0", "license": "LicenseRef-MITNC-1.0",
                "maps": meta["maps"], "build": meta["build"],
                "python": PYTHON, "packages": packages, "demo": extra}
    (out / "versions.json").write_bytes((json.dumps(versions, sort_keys=True, indent=2) + "\n").encode())
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([
        str(csc), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001",
        "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
        "/win32icon:" + str(ROOT / "calculator_ui/clock.ico"),
        "/out:" + str(out / "CS2 Timing Calculator.exe"), str(ROOT / "calculator_ui/Launcher.cs"),
    ], check=True)
    return out


def pack(out: Path) -> Path:
    archive = out.parent / (out.name + ".zip")
    with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=6) as bundle:
        for file in sorted(out.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(out.parent))
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    archive.with_name("SHA256SUMS.txt").write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--demo", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(pack(build(args.out.resolve(), args.core.resolve(), args.demo.resolve())))

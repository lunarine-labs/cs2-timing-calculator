"""Prepare one application-local copy of the seven maps. Never changes the Awpy cache."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MANIFEST = json.loads(Path(__file__).with_name("map_assets.json").read_bytes())
BUILD = MANIFEST["build"]
BASE_URL = f"https://github.com/pnxenopoulos/awpy-data/releases/download/{BUILD}/"
MARKERS = (".geometry.zip.done", ".navs.zip.done")


def valid(data: bytes, expected: list) -> bool:
    return len(data) == expected[0] and hashlib.sha256(data).hexdigest() == expected[1]


def matches(path: Path, expected: list) -> bool:
    if not path.is_file() or path.stat().st_size != expected[0]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected[1]


def complete(root: Path) -> bool:
    return all((root / m).is_file() for m in MARKERS) and all(
        matches(root / name, digest) for name, digest in MANIFEST["files"].items()
    )


def acquire(name: str, source: Path | None) -> bytes:
    size, digest = MANIFEST["archives"][name]
    if source is None:
        print(f"Downloading {name} ({size / 1e6:.1f} MB) ...", file=sys.stderr, flush=True)
        request = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "CS2-Timing-Calculator/1.0.2"})
        with urllib.request.urlopen(request, timeout=60) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("Refusing an insecure download.")
            data = response.read(size + 1)
    else:
        with (source / name).open("rb") as stream:
            data = stream.read(size + 1)
    if not valid(data, [size, digest]):
        raise ValueError(f"Unexpected size or SHA-256 for {name}.")
    return data


def write_checked(directory: Path, name: str, data: bytes) -> None:
    if not valid(data, MANIFEST["files"][name]):
        raise ValueError(f"Map verification failed for {name}.")
    path = directory / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)


def select_callouts(data: bytes) -> bytes:
    boxes = json.loads(data)
    return json.dumps({level: boxes[level] for level in MANIFEST["maps"]}).encode("utf-8")


def copy_cache(cache: Path, dest: Path) -> bool:
    root = cache / BUILD
    if not all(matches(root / name, spec) for name, spec in MANIFEST["files"].items() if name != "callouts.json"):
        return False
    boxes = root / "callouts.json"
    if not (matches(boxes, MANIFEST["archives"]["callouts.json"]) or matches(boxes, MANIFEST["files"]["callouts.json"])):
        return False
    for name in MANIFEST["files"]:
        data = (root / name).read_bytes()
        write_checked(dest, name, select_callouts(data) if name == "callouts.json" else data)
    return True


def unpack(dest: Path, source: Path | None) -> None:
    write_checked(dest, "callouts.json", select_callouts(acquire("callouts.json", source)))
    for folder in ("navs", "geometry"):
        with zipfile.ZipFile(io.BytesIO(acquire(folder + ".zip", source))) as archive:
            for name, (size, _) in MANIFEST["files"].items():
                if not name.startswith(folder + "/"):
                    continue
                # Read only pinned, flat file names. No archive path is used as an output path.
                with archive.open(name.split("/", 1)[1]) as stream:
                    write_checked(dest, name, stream.read(size + 1))


def prepare(target: Path, source: Path | None = None, offline: bool = False) -> None:
    final = target / BUILD
    if complete(final):
        return
    if final.exists():
        raise ValueError(f"Incomplete or changed map folder. Move it aside and retry: {final}")
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix=".prepare-") as tmp:
        stage = Path(tmp) / BUILD
        stage.mkdir()
        caches = [Path.home() / ".awpy"]
        if os.getenv("AWPY_DATA_DIR"):
            caches.insert(0, Path(os.environ["AWPY_DATA_DIR"]).expanduser())
        if source is not None:
            unpack(stage, source)
        elif not any(copy_cache(cache, stage) for cache in caches):
            if offline:
                raise ValueError(f"No matching local Awpy cache for build {BUILD}.")
            unpack(stage, None)
        for marker in MARKERS:
            (stage / marker).touch()
        if not complete(stage):
            raise ValueError("The prepared maps failed verification.")
        try:
            stage.rename(final)
        except OSError:
            # Another instance might have completed the same installation first.
            if not complete(final):
                raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path("maps"), help="Application cache, default ./maps")
    parser.add_argument("--from-dir", type=Path, help="Read callouts.json, navs.zip and geometry.zip locally")
    parser.add_argument("--offline", action="store_true", help="Do not download missing files")
    parser.add_argument("--check", action="store_true", help="Only verify the application cache")
    args = parser.parse_args()
    try:
        if args.check:
            return 0 if complete(args.dest / BUILD) else 1
        prepare(args.dest, args.from_dir, args.offline)
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, EOFError) as error:
        print(f"Map setup failed: {error}\nSee README.md for offline setup. {BASE_URL}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

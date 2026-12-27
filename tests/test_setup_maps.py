"""Setup uses synthetic archives here. Query tests exercise the actual seven maps."""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from cs2_timing import setup_maps as setup
from cs2_timing.atlas.auto_calibrate import ACTIVE_DUTY_MAPS
from cs2_timing.geometry.engine_visibility import BUILD


def spec(data):
    return [len(data), hashlib.sha256(data).hexdigest()]


def test_pinned_inputs_match_calculator():
    assert setup.BUILD == BUILD
    assert tuple(setup.MANIFEST["maps"]) == ACTIVE_DUTY_MAPS
    assert set(setup.MANIFEST["files"]) == {
        "callouts.json",
        *(f"geometry/{name}.mesh" for name in ACTIVE_DUTY_MAPS),
        *(f"navs/{name}.nav" for name in ACTIVE_DUTY_MAPS),
    }


@pytest.fixture
def resources(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    raw = json.dumps({"map": [1], "other": [2]}).encode()
    (source / "callouts.json").write_bytes(raw)
    files = {"callouts.json": spec(b'{"map": [1]}')}
    for group, filename in (("navs", "map.nav"), ("geometry", "map.mesh")):
        with zipfile.ZipFile(source / (group + ".zip"), "w") as z:
            z.writestr(filename, group)
            z.writestr("../unwanted", b"ignored")
        files[group + "/" + filename] = spec(group.encode())
    archives = {f.name: spec(f.read_bytes()) for f in source.iterdir()}
    monkeypatch.setattr(setup, "MANIFEST", {"maps": ["map"], "files": files, "archives": archives})
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("AWPY_DATA_DIR", raising=False)

    def deny(*args, **kwargs):
        pytest.fail("Offline setup attempted a network connection")

    monkeypatch.setattr(setup.urllib.request, "urlopen", deny)
    return source, tmp_path / "app"


def test_local_import_cache_and_repeat_launch(resources, monkeypatch):
    source, app = resources
    setup.prepare(app, source=source, offline=True)
    assert setup.complete(app / BUILD)
    assert not list(app.rglob("unwanted"))
    assert (app / BUILD / "callouts.json").read_bytes() == b'{"map": [1]}'
    setup.prepare(app)
    monkeypatch.setenv("AWPY_DATA_DIR", str(app))
    other = app.with_name("另一 目录")
    setup.prepare(other, offline=True)
    assert setup.complete(other / BUILD)


def test_verified_download_only_when_needed(resources, monkeypatch):
    source, app = resources
    requested = []

    class Response(io.BytesIO):
        def geturl(self):
            return "https://example.invalid/files"

    def fetch(request, timeout):
        assert request.full_url.startswith(setup.BASE_URL) and timeout > 0
        name = request.full_url.removeprefix(setup.BASE_URL)
        requested.append(name)
        return Response((source / name).read_bytes())

    monkeypatch.setattr(setup.urllib.request, "urlopen", fetch)
    setup.prepare(app)
    setup.prepare(app)
    assert requested == ["callouts.json", "navs.zip", "geometry.zip"]
    assert setup.complete(app / BUILD)


@pytest.mark.parametrize("name", ["geometry.zip", "navs.zip", "callouts.json"])
def test_bad_archive_is_rejected_without_leaving_a_partial_map(resources, name):
    source, app = resources
    item = source / name
    data = item.read_bytes()
    item.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(ValueError, match="SHA-256"):
        setup.prepare(app, source=source)
    assert not list(app.iterdir())
    item.write_bytes(data)
    setup.prepare(app, source=source)
    assert setup.complete(app / BUILD)


def test_inner_file_digest_is_independent_of_download(resources):
    source, app = resources
    setup.MANIFEST["files"]["geometry/map.mesh"] = spec(b"changed!")
    with pytest.raises(ValueError, match="verification failed"):
        setup.prepare(app, source=source)
    assert not list(app.iterdir())


def test_no_cache_and_no_overwrite(resources):
    source, app = resources
    with pytest.raises(ValueError, match="No matching"):
        setup.prepare(app, offline=True)
    file = app / BUILD / "callouts.json"
    file.parent.mkdir()
    file.write_bytes(b"local data")
    with pytest.raises(ValueError, match="Move it aside"):
        setup.prepare(app, source=source)
    assert file.read_bytes() == b"local data"

"""Release checks against the local UI adapter. The V1 kernel is the oracle."""

from __future__ import annotations

import json
import math
import runpy
import shutil
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
from pathlib import Path

import pytest

from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator
from cs2_timing.atlas.auto_calibrate import ACTIVE_DUTY_MAPS
from cs2_timing.atlas.inputs import normalize
from cs2_timing.geometry import load_map_context
from cs2_timing.geometry.callouts import list_map_callouts

ROOT = Path(__file__).resolve().parents[1]
APP = runpy.run_path(str(ROOT / "calculator_ui/server.py"))
TASKS = json.loads((ROOT / "tests/fixtures/before.json").read_text("utf8"))["queries"]


@pytest.mark.skipif(not shutil.which("node"), reason="Optional JS runtime for browser input checks")
def test_forward_speed_at_the_exact_v1_limit():
    js = """
    import {forwardVelocity} from './calculator_ui/web/shared.js';
    console.log(JSON.stringify(Array.from({length:721},(_,i)=>forwardVelocity(i-360,250))));
    """
    raw = subprocess.check_output(["node", "--input-type=module", "-e", js], cwd=ROOT)
    velocities = json.loads(raw)
    assert len(velocities) == 721
    for yaw, v in enumerate(velocities, -360):
        q = normalize(AtlasQuery(yaw=yaw, vel=v))
        assert 250 - 1e-10 < math.hypot(*q.vel) <= 250
        assert abs(math.remainder(math.degrees(math.atan2(*q.vel[1::-1])) - yaw, 360)) < 1e-9


@pytest.mark.skipif(sys.platform != "win32", reason="Windows app window")
def test_windows_launcher_targets_only_the_local_session(monkeypatch, tmp_path):
    # Exercise the normal window branch without opening a foreground browser during pytest.
    browser = tmp_path / "Microsoft/Edge/Application/msedge.exe"
    browser.parent.mkdir(parents=True)
    browser.touch()
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path))
    launched = []
    monkeypatch.setattr(subprocess, "Popen", launched.append)
    with APP["LocalApp"]() as server:
        APP["open_window"](server.url)
        assert launched == [[str(browser), "--app=" + server.url, APP["app_size"]()]]


@pytest.fixture(scope="module")
def local():
    with APP["LocalApp"]() as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(timeout=3)


def request(local, path, data=None, headers=None):
    conn = HTTPConnection("127.0.0.1", local.server_port, timeout=40)
    body = json.dumps(data).encode() if data is not None else None
    try:
        conn.request(
            "GET" if data is None else "POST", path, body, headers or {"Content-Type": "application/json"}
        )
        res = conn.getresponse()
        raw = res.read()
        return res.status, json.loads(raw) if res.getheader("Content-Type").startswith(
            "application/json"
        ) else raw
    finally:
        conn.close()


def test_private_server_and_static_allow_list(local):
    assert local.server_address[0] == "127.0.0.1"
    assert b'id="radar"' in request(local, "/")[1]
    assert request(local, "/ui.js")[0] == 200
    for name in ("paper.css", "grain.svg", "mark.svg", "bump.webp", "referee.webp", "scribe.webp"):
        status, content = request(local, "/" + name)
        assert status == 200
        assert content == (ROOT / "calculator_ui" / "web" / name).read_bytes()
    assert request(local, "/render_cast.py")[0] == 404
    assert request(local, "/server.py")[0] == 404
    assert request(local, "/../README.md")[0] == 404
    assert request(local, "/api/config", headers={"Host": "example.invalid"})[0] == 403
    assert request(local, "/api/config", headers={"Origin": "https://example.invalid"})[0] == 403
    assert request(local, "/api/calculate", {}, {"Content-Type": "text/plain"})[0] == 415
    assert request(local, "/api/calculate", {"start": "x" * 17000})[0] == 413
    config = request(local, "/api/config")[1]
    assert config["version"] == "1.0.0" and config["build"] == "2000955"
    assert config["maps"] == list(ACTIVE_DUTY_MAPS)
    assert config["weapons"]["awp"]["scope"] and not config["weapons"]["ak47"]["scope"]


def test_close_grace_reload_and_multiple_windows(local):
    for key in ("one", "two"):
        assert request(local, "/api/ping?page=" + key)[0] == 200
    assert request(local, "/api/leave?page=one", {})[0] == 200
    assert local.leases == {"two"} and local.last_close is None
    assert request(local, "/api/leave?page=two", {})[0] == 200
    assert not local.leases and local.active(210)
    local.last_close = time.monotonic() - 10
    assert not local.active(210)
    assert request(local, "/api/ping?page=reload")[0] == 200
    assert local.active(210)
    local.last_seen = time.monotonic() - 220
    assert not local.active(210) and local.active(0)


@pytest.mark.parametrize("level", ACTIVE_DUTY_MAPS)
def test_surfaces_preserve_exact_nav_and_roles(local, level):
    status, payload = request(local, "/api/maps/" + level)
    assert status == 200 and payload["level"] == level
    ctx = load_map_context(level)
    rows = payload["faces"]
    assert len(rows) == int(ctx.playable_start_mask.sum())
    assert sum(row[1] for row in rows) == int(ctx.main_scc_mask.sum())
    assert len(payload["walls"]) > 0
    for row, i in zip(rows, ctx.playable_start_mask.nonzero()[0], strict=True):
        assert row[1] == ctx.main_scc_mask[i]
        assert payload["names"][row[0]] == ctx.area_callouts[i]
        assert list(map(tuple, row[2:])) == ctx.nav.area(int(ctx.area_ids[i]))["corners"]
    for role in ("start", "end"):
        actual = {r["callout"]: tuple(r["pos"]) for r in payload[role]}
        expected = {
            r["callout"]: r["pos"] for r in list_map_callouts(level, include_one_way_starts=role == "start")
        }
        assert actual == expected
    if level == "de_nuke":
        assert "Silo" in {p["callout"] for p in payload["start"]}
        assert "Silo" not in {p["callout"] for p in payload["end"]}


@pytest.mark.parametrize(
    "task", TASKS, ids=[t["map_name"] + "-" + t["start"] + "-" + t["end"] for t in TASKS]
)
def test_every_historical_query_is_the_unmodified_public_result(local, task):
    q = {k: task[k] for k in ("map_name", "start", "end")}
    status, data = request(local, "/api/calculate", q)
    assert status == 200
    raw = (
        TimingAtlasCalculator()
        .calculate(AtlasQuery(**q))
        .model_dump(mode="json", exclude={"calc_latency_ms"})
    )
    assert data.pop("calc_latency_ms") >= 0
    assert data == raw
    assert data["status"] == task["status"] and data["theoretical_min_s"] == task["theory"]


@pytest.mark.parametrize(
    "q",
    [
        {"start": "Stairs", "end": "BombsiteB", "deadline_s": 17.6},
        {"start": "PalaceInterior", "end": "Stairs", "action": "rifle_move", "deadline_s": 5},
        {"start": "PalaceInterior", "end": "Stairs", "action": "shift_walk_move", "deadline_s": 5},
        {"start": "Stairs", "end": "BombsiteB", "yaw": 15},
        {"start": "PalaceInterior", "end": "Connector", "goal_mode": "arrive_point", "stop_mode": "none"},
        {
            "start": [440, -2100, -40],
            "end": [640, -2100, -40],
            "weapon": "awp",
            "posture": "scoped",
            "vel": [75, -35, 0],
            "yaw": 90,
        },
        {
            "start": "TSpawn",
            "end": "Catwalk",
            "action": "knife_switch_move",
            "posture": "crouch",
            "pitch": 22,
        },
        {
            "start": "TSpawn",
            "end": "Catwalk",
            "posture": "walk",
            "target_crouching": True,
            "stop_mode": "natural_release",
        },
        {"start": "TSpawn", "end": "Catwalk", "weapon": "knife", "stop_mode": "none"},
        {"start": "TSpawn", "end": "Catwalk", "action": "hold_angle"},
        {"start": "BackAlley", "end": "House", "route_mode": "direct"},
    ],
)
def test_custom_settings_match_v1(local, q):
    status, result = request(local, "/api/calculate", q)
    assert status == 200
    result.pop("calc_latency_ms")
    assert result == TimingAtlasCalculator().calculate(AtlasQuery(**q)).model_dump(
        mode="json", exclude={"calc_latency_ms"}
    )


def test_invalid_parameters_cannot_be_disguised_as_a_time(local):
    for body, reason in [
        ({"weapon": "bogus"}, "invalid_input"),
        ({"deadline_s": -1}, "invalid_input"),
        ({"map_name": "unknown"}, "out_of_scope"),
        ({"vel": [300, 0, 0]}, "out_of_scope"),
        ({"start": [999999, 99999, 99999]}, "out_of_scope"),
    ]:
        status, data = request(local, "/api/calculate", body)
        assert status in {400, 422} and data["status"] == reason
        assert "answer" not in data

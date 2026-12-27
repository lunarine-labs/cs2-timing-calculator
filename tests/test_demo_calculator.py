"""Pure selection checks, synthetic frame failures and comparisons to the unchanged V1 API."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from calculator_demo.query import query
from calculator_demo.reader import (
    DemoError,
    Replay,
    Round,
    elapsed_ticks,
    resolve_moment,
    round_index,
)
from calculator_demo.state import actor_input, attack_clock, selected, weapon_name
from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator

SID = "90000000000000001"
OTHER = "90000000000000002"


def frame(**change):
    return {
        "steamid": SID,
        "name": "Player",
        "team": 2,
        "tick": 200,
        "game_time": 1000.0,
        "alive": True,
        "x": 1261.0,
        "y": -289.0,
        "z": -163.3,
        "yaw": 32.0,
        "pitch": -7.0,
        "weapon": "AK-47",
        "walking": False,
        "scoped": False,
        "airborne": False,
        "flags": 65665,
        "move_type": 2,
        "duck": 0.0,
        "velocity_modifier": 1.0,
        "warmup": False,
        "freeze": False,
        "paused": False,
        "rounds_played": 1,
        "defusing": False,
        "flash_duration": 0.0,
        "clip": 26,
        "reloading": False,
        "next_primary_tick": 127872,
        "next_primary_fraction": 0.0,
        "next_attack_s": 999.0,
        **change,
    }


def prior(**change):
    return frame(**{"tick": 199, "game_time": 1000 - 1 / 64, "x": 1260, "y": -288.5, **change})


class Sample(Replay):
    def __init__(self):
        self.rounds = [Round(2, 136, 3800, "CT")]
        self.meta = {"file": "synthetic.dem", "map": "de_mirage", "patch": "test"}
        self.events = {}
        self.calls = []
        self.rows = {
            199: [prior()],
            200: [
                frame(),
                frame(steamid=OTHER, name="Other", x=-698.0, y=-241.5, z=-156.0, team=3, duck=1.0),
            ],
            328: [frame(tick=328, game_time=1002.0, x=1260.0, y=-100.0, weapon="AWP", yaw=180.0)],
        }

    def read(self, ticks):
        self.calls.append(ticks)
        return {t: self.rows.get(t, []) for t in ticks}


def error(reason, fn, *a, **kw):
    with pytest.raises(DemoError) as exc:
        fn(*a, **kw)
    assert exc.value.code == reason


def test_round_clock_ignores_practice_does_not_guess_restarts_or_cross_round():
    events = {
        "round_start": [{"tick": 5}, {"tick": 1000}, {"tick": 2000}],
        "round_freeze_end": [
            {"tick": 7, "warmup": True, "rounds_played": 0},
            {"tick": 1070, "rounds_played": 0},
            {"tick": 2100, "rounds_played": 0},
        ],
        "round_end": [
            {"winner": None, "tick": 0},
            {"tick": 250, "winner": "CT"},
            {"tick": 1600, "winner": "T"},
            {"tick": 5000, "winner": "CT"},
        ],
    }
    rounds = round_index(events)
    assert [r.live_tick for r in rounds] == [1070, 2100]
    error("ambiguous_round", resolve_moment, rounds, None, 1, "0")
    assert resolve_moment(rounds, 2144, None, None) == (2144, rounds[1])
    assert resolve_moment(rounds[:1], None, 1, "2.5")[0] == 1230
    error("outside_round", resolve_moment, rounds[:1], None, 1, "9")
    assert elapsed_ticks("1:13.359375") == elapsed_ticks("73.359375") == 4695
    assert elapsed_ticks("0.0078125") == 1


@pytest.mark.parametrize("text", ["-1", "nan", "Inf", "1:60", "1:01:00", "", "abc"])
def test_invalid_elapsed(text):
    error("invalid_input", elapsed_ticks, text)


def test_high_ids_ambiguity_and_no_substring_player_match():
    rows = [frame(), frame(steamid=OTHER)]
    assert selected(rows, OTHER)["steamid"] == OTHER
    error("ambiguous_player", selected, rows, "player")
    error("player_not_found", selected, rows, "Play")
    error("same_player", query, Sample(), tick=200, player=SID, target="Player")


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("M4A1-S", "m4a1_silencer"),
        ("M4A4", "m4a4"),
        ("Galil AR", "galilar"),
        ("knife", "knife"),
        ("knife_t", "knife"),
        ("Karambit", "knife"),
        ("Ursus Knife", "knife"),
        ("SSG 08", "ssg08"),
    ],
)
def test_replay_names(name, code):
    assert weapon_name(name) == code


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"alive": False}, "not_alive"),
        ({"airborne": True}, "not_grounded"),
        ({"flags": 0}, "not_grounded"),
        ({"move_type": 9}, "not_grounded"),
        ({"duck": 0.4}, "partial_duck"),
        ({"duck": 1, "scoped": True, "weapon": "AWP"}, "combined_posture"),
        ({"defusing": True}, "restricted_motion"),
        ({"velocity_modifier": 0.7}, "restricted_motion"),
        ({"warmup": True}, "inactive_round"),
        ({"freeze": True}, "inactive_round"),
        ({"paused": True}, "inactive_round"),
        ({"clip": 0}, "empty_clip"),
        ({"weapon": "P250"}, "unsupported_weapon"),
        ({"weapon": "Smoke Grenade"}, "unsupported_weapon"),
        ({"weapon": None}, "missing_state"),
        ({"game_time": 1001}, "clock_gap"),
        ({"x": float("nan")}, "missing_state"),
        ({"pitch": None}, "missing_state"),
        ({"x": 1260 + 250.0001 / 64, "y": -288.5}, "excess_speed"),
        ({"next_primary_fraction": None}, "missing_state"),
        ({"reloading": True}, "weapon_clock"),
    ],
)
def test_no_silent_fallback(change, reason):
    error(reason, actor_input, frame(**change), [prior()], 128, needs_ready=True)


def test_missing_previous_or_current_frame_never_defaults_to_zero():
    s = Sample()
    for rows in ([], [prior(tick=198)], [prior(steamid=OTHER)], [prior(alive=False)], [prior(), prior()]):
        s.rows[199] = rows
        error("missing_previous_tick", query, s, tick=200, player=SID, end="Shop")
        sample = query(s, tick=200, player="Player")["players"][0]
        assert sample["observed"]["tick"] == 200
        assert sample["velocity_hu_s"] is None
    error("missing_tick", query, s, tick=201, player=SID, end="Shop")


def test_clock_uses_game_seconds_and_fractional_lock_not_demo_index():
    a = frame(
        weapon="USP-S",
        reloading=True,
        clip=0,
        next_attack_s=1000.2578125,
        next_primary_tick=128032,
        next_primary_fraction=0.5,
    )
    assert attack_clock([a]) == 128
    assert attack_clock([dict(a, next_primary_tick=64016)]) == 64
    assert attack_clock([a, dict(a, next_primary_tick=64016)]) is None
    fields, derived, _ = actor_input(a, [prior()], 128, needs_ready=True)
    assert derived["weapon_wait_s"] == fields["reload_remaining_s"] == 0.2578125
    assert fields["weapon_deploy_remaining_s"] == 0
    error("weapon_clock", actor_input, a, [prior()], None, needs_ready=True)
    cool = frame(next_primary_tick=128012, next_primary_fraction=0.25)
    fields, derived, _ = actor_input(cool, [prior()], 128, needs_ready=True)
    assert fields["weapon_deploy_remaining_s"] == 12 / 128 + 0.25 / 64
    assert fields["reload_remaining_s"] == 0
    assert derived["velocity_hu_s"] == [64, -32, 0]


def test_no_future_frames_for_initial_conditions_and_shot_filter():
    s = Sample()
    s.events["weapon_fire"] = [
        {"tick": t, "user_steamid": sid, "weapon": name}
        for t, sid, name in [
            (200, SID, "weapon_ak47"),
            (201, OTHER, "weapon_ak47"),
            (202, SID, "weapon_smokegrenade"),
            (203, SID, "weapon_knife_m9_bayonet"),
            (1000, SID, "weapon_deagle"),
            (204, SID, "weapon_ak47"),
        ]
    ]
    a = query(s, number=2, at="1.0", player="pLayer", target=OTHER)
    assert s.calls == [[199, 200]]
    assert a["recorded_next_gunfire"] == {
        "tick": 204,
        "elapsed_s": 4 / 64,
        "weapon": "weapon_ak47",
        "event": "weapon_fire",
        "target": None,
    }
    s.events["player_death"] = [{"tick": 203, "user_steamid": SID}]
    b = query(s, tick=200, player=SID, target="Other")
    assert b["recorded_next_gunfire"] is None
    assert a["prediction"]["answer"] == b["prediction"]["answer"]
    assert b["prediction"]["answer"]["observation"] is None
    assert b["estimated_demo_ticks"]["first_los"] == 200 + round(b["prediction"]["first_los_s"] * 64)


def test_exact_match_to_normal_v1_call():
    s = Sample()
    s.rows[200][0].update(weapon="AWP", walking=True, scoped=True, flash_duration=1.4)
    d = query(s, tick=200, player=SID, target="Other", deadline=14)
    q = AtlasQuery(
        map_name="de_mirage",
        start=(1261, -289, -163.3),
        end=(-698, -241.5, -156),
        yaw=32,
        pitch=-7,
        posture="scoped",
        weapon="awp",
        target_crouching=True,
        action="shift_walk_move",
        vel=(64, -32, 0),
        deadline_s=14,
    )
    baseline = TimingAtlasCalculator().calculate(q).model_dump(mode="json")
    for item in (baseline, d["prediction"]):
        item.pop("calc_latency_ms")
    assert d["prediction"] == baseline
    assert d["actor"]["flash_duration"] == 1.4
    assert any("致盲" in t for t in d["notes"])
    json.dumps(d, allow_nan=False)


def test_later_position_never_replaces_initial_weapon_or_angle():
    s = Sample()
    data = query(s, tick=200, player=SID, to_tick=328)
    assert data["destination"]["elapsed_s"] == 2
    q = data["prediction"]["inputs"]
    assert q["weapon"] == "ak47" and q["yaw"] == 32 and q["end"] == [1260, -100, -163.3]
    assert q["goal_mode"] == "arrive_point" and q["stop_mode"] == "none"
    assert data["prediction"]["answer"]["model"]["arrival_s"] > 0
    assert "shot" not in data["estimated_demo_ticks"]
    for t in [199, 200, 3801]:
        error("outside_round", query, s, tick=200, player=SID, to_tick=t)
    s.rows[328][0]["game_time"] = 1003
    error("clock_gap", query, s, tick=200, player=SID, to_tick=328)
    s.events["player_death"] = [{"tick": 201, "user_steamid": SID}]
    error("not_alive", query, s, tick=200, player=SID, to_tick=328)


def test_stage_ends_and_unknown_destinations():
    s = Sample()
    s.rounds = [Round(2, 136, 201, "CT")]
    a = query(s, tick=200, player=SID, end="BombsiteB")
    assert a["estimated_demo_ticks"] == {}
    error("invalid_input", query, s, tick=200, end="BombsiteB")
    error("invalid_input", query, s, tick=200, player=SID, end="???")
    error("out_of_scope", query, s, tick=200, player=SID, end="-300000,0,0")
    s.rows[200][1]["alive"] = False
    error("not_alive", query, s, tick=200, player=SID, target="Other")


def test_bad_replay(tmp_path):
    pytest.importorskip("demoparser2")
    f = tmp_path / "无效 录像.dem"
    f.write_bytes(b"not a demo")
    error("invalid_demo", Replay, f)


@pytest.mark.parametrize("quote", ["'", '"', ""])
def test_console_first_line_bom_and_spaces(monkeypatch, quote):
    import calculator_demo.__main__ as cli

    file = "比赛 录像/第一场.dem"
    answers = iter(["\ufeff" + quote + file + quote, "\ufeff200", "1", "2", "", "q"])
    called = []
    sample = Sample()
    sample.index = lambda: {"kind": "index"}
    monkeypatch.setattr("sys.argv", ["cs2demo", "-i"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(cli, "Replay", lambda p: called.append(p) or sample)
    seen = []
    monkeypatch.setattr(cli, "show", seen.append)
    assert cli.main() == 0
    assert called == [file]
    assert [d["kind"] for d in seen] == ["index", "snapshot", "timing"]
    assert seen[1]["moment"]["players_in_frame"] == 2
    assert seen[2]["actor"]["steamid"] == SID
    assert seen[2]["destination"]["observed"]["steamid"] == OTHER


def test_real_demo_if_present():
    pytest.importorskip("demoparser2")
    f = os.environ.get("CS2_TEST_MIRAGE_DEMO")
    if not f:
        pytest.skip("Set CS2_TEST_MIRAGE_DEMO to the local MOUZ NXT vs Ursa Mirage recording.")
    replay = Replay(Path(f))
    a = query(replay, number=10, at="1:13.359375", player="ay0k", target="karnez")
    assert a["moment"]["tick"] == 85997
    # Compare exact identifiers without putting the account numbers in the source.
    assert hashlib.sha256(a["actor"]["steamid"].encode()).hexdigest() == (
        "33a18513ab05953b6c4a398a0aae8fbdce632cf7dcaa10b44c427521ebe55d2e"
    )
    assert a["actor"]["weapon"] == "AK-47"
    assert a["prediction"]["inputs"]["posture"] == "walk"
    assert a["prediction"]["inputs"]["vel"][0:2] == pytest.approx([-70.25, -86.921875], abs=0.01)
    assert hashlib.sha256(a["destination"]["observed"]["steamid"].encode()).hexdigest() == (
        "87975e6ba0929bbd4cb3f8c9e1edd803f75d7d8cbaee43873dc1a4496434889f"
    )
    assert a["recorded_next_gunfire"]["tick"] == 86058
    assert a["prediction"]["answer"]["observation"] is None
    assert a["estimated_demo_ticks"]["shot"] == 86886
    assert a["prediction"]["inputs"]["end"] == pytest.approx([-1180.58679, -702.15479, -167.96875])
    assert a["prediction"]["inputs"]["vel"] == a["derived"]["velocity_hu_s"][:2] + [0]
    assert len(query(replay, tick=85997)["players"]) == 10

"""Release acceptance. Compare like events on matched inputs, including negative cases."""

import json
import math
import statistics
from collections import Counter
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator, TimingParameterBank
from cs2_timing.atlas.inputs import OutOfScope
from cs2_timing.atlas.param_bank import classify_weapon
from cs2_timing.cli import calculator_app

STAIRS = {"start": "Stairs", "end": "BombsiteB"}
LOBBY = {"map_name": "de_nuke", "start": "LockerRoom", "end": "Lobby"}
WATER = {"map_name": "de_overpass", "start": "Alley", "end": "Connector"}
HOUSE = {"start": "BackAlley", "end": "House", "route_mode": "direct"}
CALC = TimingAtlasCalculator()


def ask(**options):
    return CALC.calculate(AtlasQuery(**options))


def test_all_historical_pairs_preserve_failures_and_surface_exact_matches():
    tasks = json.loads(Path("tests/fixtures/before.json").read_text(encoding="utf8"))["queries"]
    assert len(tasks) == len({(x["map_name"], x["start"], x["end"]) for x in tasks}) == 42
    assert set(Counter(x["map_name"] for x in tasks).values()) == {6}
    matched = 0
    alternatives = set()
    for task in tasks:
        q = AtlasQuery(**{k: task[k] for k in ("map_name", "start", "end")})
        base = CALC.calculate(q)
        full = CALC.calculate(q.model_copy(update={"include_motion": True}))
        assert base.answer == full.answer
        assert (base.route_via, base.status, base.theoretical_min_s) == (
            task["via"],
            task["status"],
            task["theory"],
        )
        assert not any(c.selected and c.status == "rejected" for c in base.candidates)
        assert not base.executed_routes and base.route_comparison is None
        assert base.empirical_median_s is base.empirical_p90_s is None
        valid = [
            c
            for c in base.candidates
            if c.status != "rejected" and not c.equivalent_to and c.predicted_los_s is not None
        ]
        if valid:
            assert base.answer.fastest_los.first_los_s <= min(c.predicted_los_s for c in valid)
        obs = base.answer.observation
        if obs:
            assert obs.attempts == obs.successes >= 3
            assert 0 <= obs.first_los_s <= obs.ready_s < obs.shot_s
            matched += 1
            if base.status == "no_executable_candidate":
                assert base.answer.status == "measured_alternative" and base.answer.model is None
                assert not any(c.selected for c in base.candidates)
                alternatives.add((q.map_name, q.start, q.end))
        else:
            assert base.answer.confidence == "simulation_only"
            assert not any(row.selected for row in full.executed_routes)
    assert matched == 18
    assert alternatives == {
        ("de_mirage", "Stairs", "BombsiteB"),
        ("de_mirage", "Ladder", "BombsiteA"),
        ("de_ancient", "BombsiteA", "Ruins"),
        ("de_overpass", "Alley", "Connector"),
    }


@pytest.mark.parametrize(
    "kw,tag,los,ready,shot,successes,passed",
    [
        (STAIRS, "J032", 17.421875, 17.421875, 17.515625, 125, 41),
        (LOBBY, "J010", 11.65625, 11.71875, 11.8125, 144, 48),
    ],
)
def test_direct_query_separates_fixed_events_heldout_data_and_forecast(
    kw, tag, los, ready, shot, successes, passed
):
    r = ask(**kw, deadline_s=shot)
    o = r.answer.observation
    assert (o.trial, o.first_los_s, o.ready_s, o.shot_s) == (tag, los, ready, shot)
    assert o.measured_minus_prediction.shot_s == shot - o.prediction.shot_s
    assert o.measured_minus_prediction.ready_s == ready - o.prediction.ready_s
    assert r.answer.deadline.meets_deadline and r.answer.deadline.slack_s == 0
    assert o.attempts == 3 and o.source == "phase9"
    h = o.perturbations
    assert (h.successes, h.attempts, h.repeatable, h.conditions) == (successes, 144, passed, 48)
    assert sum(h.failures.values()) == 144 - successes
    cases = json.loads(Path("src/cs2_timing/atlas/robust_cases.json").read_text(encoding="utf8"))
    checks = [
        c["outcomes"][tag] for c in cases.values() if c["cohort"] == "H" and c["map_name"] == r.map_name
    ]
    success = [a["discharge_s"] for c in checks for a in c["attempts"] if a["strict"]]
    assert h.successful_mean_s == statistics.fmean(success)
    assert h.successful_p90_s == pytest.approx(statistics.quantiles(success, n=10, method="inclusive")[8])
    assert r.answer.deadline.repeatable_conditions_by_deadline == sum(
        c["repeatable"] and all(a["discharge_s"] <= shot for a in c["attempts"]) for c in checks
    )
    later = ask(**kw, deadline_s=shot - 0.000001)
    assert not later.answer.deadline.meets_deadline and later.answer.deadline.slack_s == -0.000001
    assert later.answer.observation == o


def test_different_routes_do_not_create_spurious_deltas():
    r = ask(**LOBBY, deadline_s=12)
    o = r.answer.observation
    assert o.via == "Admin" and r.route_via == "Roof"
    assert r.answer.deadline.trial == o.trial and r.answer.deadline.slack_s == 0.1875
    assert r.answer.deadline.repeatable_conditions_by_deadline == 34
    assert o.measured_minus_prediction.shot_s == -0.03125
    assert o.perturbations.time_for_90pct_s == 12.765625
    assert r.answer.fastest_los.trial == "J010" and r.answer.fastest_los.first_los_s < r.first_los_s


def test_same_trial_event_extract_matches_raw_archives():
    import runpy

    module = runpy.run_path("scripts/v1_events.py")
    reference = module["export"]()
    assert reference == json.loads(Path("src/cs2_timing/atlas/fixed_events.json").read_text(encoding="utf8"))
    misses = [r for group in reference.values() for r in group.get("M10", [])]
    assert len(misses) == 3 and not any(m["success"] for m in misses)


def test_fastest_geometric_ray_and_preferred_action_can_differ():
    r = ask(map_name="de_dust2", start="ARamp", end="Catwalk", deadline_s=10, deadline_event="first_los")
    fastest = r.answer.fastest_los
    assert r.route_via == "LowerTunnel" and fastest.via == "direct"
    assert fastest.first_los_s < r.first_los_s
    assert "previously_blocked_approach" in fastest.constraints
    assert r.answer.deadline.time_s == fastest.first_los_s
    assert r.answer.deadline.via == fastest.via and r.answer.deadline.basis == "simulation"


def test_single_success_is_evidence_but_not_a_repeatable_reference():
    r = ask(map_name="de_anubis", start="Alley", end="Fountain")
    assert r.answer.evidence["corridor"]["engine_verified"] >= 1
    assert r.answer.observation is None
    assert r.answer.confidence == "simulation_only" and "no_repeatable_server_reference" in r.answer.warnings


@pytest.mark.parametrize(
    "level,start,end,deadline,los",
    [
        ("de_dust2", "ARamp", "Hole", 10, 11.453125),
        ("de_dust2", "ARamp", "Middle", 12, 13.5),
        ("de_anubis", "Fountain", "BombsiteB", 17, 18.90625),
    ],
)
def test_old_geometric_shortcuts_must_not_turn_into_deadline_success(level, start, end, deadline, los):
    result = ask(map_name=level, start=start, end=end, deadline_s=deadline, deadline_event="first_los")
    answer = result.answer
    assert answer.fastest_los.first_los_s < deadline < los
    assert answer.observation.measured_minus_prediction.first_los_s > 1
    assert answer.deadline.basis == "server_reference"
    assert answer.deadline.trial == answer.observation.trial
    assert answer.deadline.time_s == los and answer.deadline.slack_s == deadline - los
    assert answer.deadline.meets_deadline is False


def test_unsupported_sample_range_and_no_implicit_source_change():
    from cs2_timing.atlas.schema import CalibrationMatchInfo

    class Bank:
        def lookup(self, **_):
            return CalibrationMatchInfo(
                source="pro_match",
                matched_level=4,
                matched_bucket_key="test",
                sample_n=100,
                shrinkage_weight=0.8,
                ratio_mean=1.2,
                ratio_median=1.1,
                ratio_p90=1.9,
                ratio_std=0.2,
                sufficiency="sufficient",
            )

    r = TimingAtlasCalculator(bank=Bank()).calculate(AtlasQuery(goal_mode="arrive_point"))
    assert r.answer.model.arrival_s > 12
    assert r.answer.empirical_status == "outside_sample_range"
    assert r.empirical_mean_s is r.empirical_p90_s is None
    assert r.answer.model.ready_s < r.answer.model.aim_complete_s
    assert r.answer.model.aim_complete_s == r.ready_to_fire_s


def test_water_requires_the_successful_controller_and_direct_is_separate():
    r = ask(**WATER, deadline_s=11.43)
    o = r.answer.observation
    assert r.status == "no_executable_candidate" and r.theoretical_min_s is None
    assert o.via == "Water" and o.shot_s == 11.4375 and o.controls
    assert not r.answer.deadline.meets_deadline and r.answer.deadline.slack_s == -0.0075
    assert r.answer.deadline.basis == "server_reference"
    assert not any(c.selected for c in r.candidates)
    restricted = ask(**WATER, route_mode="direct")
    assert restricted.answer.observation is None or restricted.answer.observation.via == "direct"
    assert not ask(**WATER, visibility_state="mesh_only").answer.observation


def test_only_exact_coordinates_can_use_records_and_rejections():
    ref = ask(**STAIRS)
    exact = ask(start=ref.start_pos, end=ref.end_pos)
    assert exact.answer.observation == ref.answer.observation
    shifted = (ref.start_pos[0] + 0.00001, *ref.start_pos[1:])
    for preserve in (False, True):
        r = ask(start=shifted, end=ref.end_pos, include_motion=True, preserve_coordinates=preserve)
        assert r.answer.observation is None and not r.executed_routes and r.route_comparison is None
        assert not any(c.engine_attempts or c.execution_trials for c in r.candidates)
        assert ("coordinates_snapped" in r.answer.warnings) != preserve
    assert ask(start=shifted, end=ref.end_pos).start_pos == shifted


@pytest.mark.parametrize(
    "change",
    [
        {"yaw": 0.001},
        {"pitch": 0.5},
        {"posture": "walk"},
        {"vel": [0, 1, 0]},
        {"weapon": "m4a1"},
        {"is_reloading": True},
        {"reload_remaining_s": 1},
        {"weapon_deploy_remaining_s": 0.1},
        {"target_crouching": True},
        {"action": "knife_switch_move"},
        {"stop_mode": "natural_release"},
        {"goal_mode": "arrive_point"},
    ],
)
def test_input_variants_do_not_inherit_mirage_server_evidence(change):
    r = ask(**STAIRS, **change)
    assert not r.answer.observation and not any(c.engine_attempts for c in r.candidates)
    assert not r.fastest_repeat_via and not r.verified_alternative


def test_modelled_deadline_uses_the_requested_event_even_at_zero():
    for mode, field in [("arrival", "arrival_s"), ("ready", "ready_s")]:
        r = ask(goal_mode="arrive_point", deadline_event=mode, deadline_s=13.25)
        assert r.answer.deadline.time_s == getattr(r.answer.model, field)
        assert r.answer.deadline.meets_deadline == (mode == "arrival")
        assert not r.first_los_s and not r.answer.model.shot_s
    r = ask(goal_mode="arrive_point", deadline_s=13.3)
    direct = ask(goal_mode="arrive_point", route_mode="direct")
    assert r.answer.model.arrival_s == min(
        c.predicted_arrival_s for c in r.candidates if c.selected or c.status != "rejected"
    )
    assert r.answer.model.arrival_s < direct.answer.model.arrival_s
    assert r.answer.deadline.basis == "simulation" and r.answer.deadline.event == "arrival"
    r = ask(start="Connector", end="Connector", deadline_s=0, deadline_event="first_los")
    assert r.first_los_s == 0 and r.answer.deadline.meets_deadline
    assert ask(stop_mode="none", deadline_s=5, deadline_event="shot").answer.deadline.meets_deadline is None
    assert ask(weapon="knife", deadline_s=5, deadline_event="ready").answer.deadline.basis == "unavailable"
    blocked = ask(action="hold_angle", deadline_s=10)
    assert blocked.status == "no_los" and blocked.answer.deadline.meets_deadline is None
    assert blocked.theoretical_min_s is blocked.empirical_mean_s is None
    assert ask(action="flash_support", has_flash=False).theoretical_min_s is None


def test_empty_sparse_coarse_and_supported_are_distinct(tmp_path):
    baseline = ask()
    assert baseline.answer.empirical_status == "coarse_only" and baseline.calibration.sample_n >= 25
    assert baseline.empirical_mean_s is baseline.empirical_p90_s is None
    q = AtlasQuery(**HOUSE)
    supported = CALC.calculate(q)
    assert supported.answer.empirical_status == "modelled_distribution"
    assert supported.answer.confidence == "simulation_only"
    assert supported.empirical_p90_s > supported.empirical_median_s >= supported.theoretical_min_s
    s = CALC.bank.by_key[supported.calibration.matched_bucket_key]
    for n, label in [
        (4, "insufficient_data"),
        (5, "mean_only"),
        (24, "mean_only"),
        (25, "modelled_distribution"),
    ]:
        bank = TimingParameterBank([s.model_copy(update={"n": n})])
        r = TimingAtlasCalculator(bank).calculate(q)
        assert r.answer.empirical_status == label
        assert (r.empirical_mean_s is not None) == (n >= 5)
        assert (r.empirical_p90_s is not None) == (n >= 25)
        assert (r.empirical_median_s is not None) == (n >= 25)
    missing = tmp_path / "never-created"
    empty = TimingAtlasCalculator(bank_dir=missing).calculate(q)
    assert not missing.exists() and empty.answer.empirical_status == "insufficient_data"
    assert empty.empirical_mean_s is None and empty.empirical_std_s is None
    assert ask(**HOUSE, source_preference="human_calib").empirical_median_s is None
    assert classify_weapon("deagle") == "pistol" and classify_weapon("mp9") == "smg"
    assert ask(**HOUSE, weapon="deagle").empirical_mean_s is None


def test_pose_weapon_and_motion_are_real_inputs():
    regular = ask()
    walking = ask(posture="walk")
    assert walking.theoretical_min_s == ask(action="shift_walk_move").theoretical_min_s
    assert walking.theoretical_min_s > regular.theoretical_min_s
    assert "aim_settle" not in [n.node_id for n in ask(weapon="knife").timeline]
    assert ask(weapon="AK-47").weapon == "ak47"
    assert ask(weapon="desert eagle").weapon == "deagle"
    assert ask(weapon="ssg08").timeline[-1].duration_s == 0.28
    assert ask(weapon="awp", posture="scoped").timeline[-1].duration_s == 0.30
    q = {
        "start": (440, -2100, -40),
        "end": (640, -2100, -40),
        "goal_mode": "arrive_point",
        "route_mode": "direct",
    }
    times = [ask(**q, vel=(vx, 0, 0)).answer.model.arrival_s for vx in (-120, 0, 120)]
    assert times[0] > times[1] > times[2]
    waiting = ask(**q, reload_remaining_s=2, posture="crouch")
    reload = next(n for n in waiting.timeline if n.node_id == "weapon_ready_init")
    assert reload.start_s == 0 and reload.end_s == 2 and "move_primary_leg" in reload.parallel_with
    assert waiting.ready_to_fire_s == pytest.approx(2.08)
    assert "assumed_full_reload" in ask(**q, is_reloading=True).answer.warnings


@pytest.mark.parametrize(
    "args,error",
    [
        ({"start": "99999,99999,99999"}, OutOfScope),
        ({"vel": (0, 0, 10)}, OutOfScope),
        ({"map_name": "de_invented"}, OutOfScope),
        ({"vel": (251, 0, 0)}, OutOfScope),
        ({"start": "nan,0,0"}, ValueError),
        ({"weapon": "not_a_gun"}, ValueError),
        ({"start": " "}, ValueError),
        ({"start": "a"}, ValueError),
        ({"posture": "scoped"}, ValueError),
        ({"deadline_s": -0.001}, ValueError),
        ({"reload_remaining_s": -1}, ValueError),
        ({"yaw": math.nan}, ValueError),
        ({"vel": (0, math.inf, 0)}, ValueError),
    ],
)
def test_bad_inputs_cannot_silently_match_data(args, error):
    with pytest.raises(error):
        ask(**args)


def test_cli_deadline_json_and_normal_output_from_another_directory(tmp_path, monkeypatch):
    runner = CliRunner()
    monkeypatch.chdir(tmp_path)
    args = ["--start", "Stairs", "--end", "BombsiteB", "--deadline", "17.6"]
    result = runner.invoke(calculator_app, args + ["--json-out"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["answer"]["observation"]["trial"] == "J032"
    assert payload["answer"]["deadline"]["slack_s"] == 0.084375
    assert payload["answer"]["deadline"]["repeatable_conditions_by_deadline"] == 30
    shown = runner.invoke(calculator_app, args, terminal_width=130)
    assert "17.516" in shown.output and "J032" in shown.output and "30/48" in shown.output
    for arg, status in [(["--vel", "0,0,1"], "out_of_scope"), (["--weapon", "rock"], "invalid_input")]:
        failed = runner.invoke(calculator_app, [*arg, "--json-out"])
        assert failed.exit_code == 2 and json.loads(failed.output)["status"] == status
    comparison = runner.invoke(calculator_app, ["--compare", "--json-out"])
    assert len(json.loads(comparison.output)) == 4
    assert not list(tmp_path.iterdir())

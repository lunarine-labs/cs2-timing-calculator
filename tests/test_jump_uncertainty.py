"""Report-only jump uncertainty. References must never become route times or observations."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest
from rich.console import Console

from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator
from cs2_timing.atlas.presentation import print_answer
from cs2_timing.atlas.schema import AtlasResult

ROOT = Path(__file__).resolve().parents[1]
JUNGLE = {"map_name": "de_mirage", "start": "Apartments", "end": "Jungle"}


@pytest.fixture(scope="module")
def calc():
    return TimingAtlasCalculator()


def test_uncertainty_is_visible_but_does_not_change_decisions(calc):
    q = AtlasQuery(**JUNGLE)
    base = calc.calculate(q)
    assert base.num_jumps == base.num_drops == 2
    a = base.answer
    assert a.model is not None
    u = a.jump_uncertainty
    assert u is not None and not u.included_in_total
    assert u.route_error_s is None
    assert u.timing is not None and u.timing.conditions == 20 and u.timing.repeats == 3
    assert u.timing.build == "2000955"
    assert len(u.timing.crossings) == 5  # no multiplication by number of jumps or drops
    for detail in (False, True):
        result = calc.calculate(
            AtlasQuery(
                **JUNGLE, include_motion=detail, deadline_s=a.model.first_los_s, deadline_event="first_los"
            )
        )
        assert result.answer.jump_uncertainty == u
        assert result.answer.model == a.model
        assert result.answer.observation == a.observation
        assert result.answer.deadline.slack_s == 0
        assert result.answer.deadline.meets_deadline
        assert AtlasResult.model_validate_json(result.model_dump_json()).answer == result.answer


def test_crossings_come_from_all_60_runs(calc):
    # Server observations only: each row has the first contact and 34 relative positions.
    with (ROOT / "tests/fixtures/rejump.csv").open(encoding="utf-8", newline="") as raw:
        tracks = list(csv.DictReader(raw))
    assert len(tracks) == 60
    assert {(int(r["delay_ticks"]), int(r["rep"])) for r in tracks} == {
        (i, j) for i in range(20) for j in range(3)
    }
    refs = calc.calculate(AtlasQuery(**JUNGLE)).answer.jump_uncertainty.timing
    assert [c.distance_hu for c in refs.crossings] == [16, 32, 48, 64, 80]
    for c in refs.crossings:
        elapsed = []
        for r in tracks:
            assert int(r["press1"]) == 48 and int(r["press2"]) == 96 + int(r["delay_ticks"])
            assert int(r["contact"]) == 96 and float(r["hu_0"]) == 0
            position = [float(r[f"hu_{t}"]) for t in range(34)]
            assert position == sorted(position)
            crossed = next(t for t, hu in enumerate(position) if hu >= c.distance_hu)
            elapsed.append(crossed / 64)
        assert c.elapsed_s == (min(elapsed), max(elapsed))
        assert c.extra_s == (0.0, max(elapsed) - min(elapsed))


def test_paper_sweeps_are_not_pooled_or_converted_to_seconds(calc):
    u = calc.calculate(AtlasQuery(**JUNGLE)).answer.jump_uncertainty
    s = u.study
    assert s.horizontal_hu_s == 275
    assert s.fixed_gap_ms == 16 and s.approx_fall_hu_s == 256
    assert sum(len(b.points) for b in s.by_fall_hu_s) * s.n_per_fall == 88000
    assert sum(len(b.points) for b in s.by_gap_ms) * s.n_per_gap == 45000
    assert s.by_fall_hu_s[0].points == (100, 128, 160)
    assert s.by_fall_hu_s[0].retained_pct == (72.9, 74.1)
    assert s.by_fall_hu_s[-1].retained_pct == (47.9, 48.6)
    assert s.by_gap_ms[0].perfect_pct == (0, 16.1)
    assert s.by_gap_ms[-1].retained_pct == (31.8, 43.1)
    for b in (*s.by_fall_hu_s, *s.by_gap_ms):
        assert all(0 <= p <= r <= 100 for p, r in zip(b.perfect_pct, b.retained_pct, strict=True))
    assert u.timing.crossings[3].extra_s == (0, 7 / 64)


def test_fall_window_is_a_separate_theoretical_duration(calc):
    ref = calc.calculate(AtlasQuery(**JUNGLE, weapon="m4a1_silencer")).answer.jump_uncertainty
    assert ref.timing is None and ref.route_error_s is None
    # Author's constant-gravity appendix. Times are for the final 2 hu, not lost time.
    for group, expected in zip(
        ref.study.by_fall_hu_s,
        ((12.91713, 21.92236), (6.727, 10.20842), (3.91824, 5.02525), (2.0016, 3.34077)),
        strict=True,
    ):
        assert group.last_two_hu_ms == pytest.approx(expected, abs=0.000005)
    assert all("last_two_hu_ms" not in b.model_dump() for b in ref.study.by_gap_ms)
    assert ref.study.by_gap_ms[1].retained_pct == (50.6, 62.9)


@pytest.mark.parametrize(
    "opts",
    [
        {"posture": "walk"},
        {"posture": "crouch"},
        {"weapon": "awp", "posture": "scoped"},
        {"weapon": "m4a1_silencer"},
        {"action": "knife_switch_move"},
        {"weapon": "knife", "stop_mode": "none"},
    ],
)
def test_different_equipment_and_controls_do_not_borrow_ak_timing(calc, opts):
    result = calc.calculate(AtlasQuery(**JUNGLE, **opts))
    assert result.num_jumps + result.num_drops
    u = result.answer.jump_uncertainty
    assert u is not None and u.timing is None and u.route_error_s is None
    assert u.study.by_gap_ms


@pytest.mark.parametrize(
    "opts",
    [
        {
            "start": (440, -2100, -40),
            "end": (640, -2100, -40),
            "goal_mode": "arrive_point",
            "stop_mode": "none",
        },
        {"start": "Stairs", "end": "BombsiteB"},
        {"start": "TSpawn", "end": "TSpawn"},
        {**JUNGLE, "action": "hold_angle"},
        {**JUNGLE, "action": "flash_support"},
    ],
)
def test_no_hint_on_flat_inactive_or_unavailable(calc, opts):
    result = calc.calculate(AtlasQuery(**opts))
    assert result.answer.jump_uncertainty is None


def test_cli_and_compatibility_with_frozen_results(calc):
    result = calc.calculate(AtlasQuery(start="Apartments", end="PalaceAlley"))
    assert not result.num_jumps and result.num_drops == 3
    out = io.StringIO()
    print_answer(Console(file=out, width=140, color_system=None), result)
    text = out.getvalue()
    assert "可能误差" in text and "64 hu" in text and "109.4" in text
    assert "未计入" in text and "保速" in text
    old = json.loads(result.model_dump_json())
    old["answer"].pop("jump_uncertainty")
    assert AtlasResult.model_validate(old).answer.jump_uncertainty is None

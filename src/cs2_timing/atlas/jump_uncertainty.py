"""Conditional references for reporting only. No route-level residual is known."""

from __future__ import annotations

from math import sqrt
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

if TYPE_CHECKING:
    from .schema import AtlasResult


class StudyBand(BaseModel, frozen=True):
    """Extrema of measured rates at these discrete settings, not confidence bounds."""

    points: tuple[float, ...]
    perfect_pct: tuple[float, float]
    retained_pct: tuple[float, float]  # perfect + restored horizontal speed


class FallBand(StudyBand):
    # Appendix: constant gravity, last 2 hu to the floor. Never a time penalty.
    last_two_hu_ms: tuple[float, float]


class JumpStudy(BaseModel, frozen=True):
    statistic: Literal["observed_min_max_across_settings"] = "observed_min_max_across_settings"
    source: str = (
        "https://github.com/zer0k-z/cs2-movement-issue-bhop/blob/"
        "58e80d1f462dcf31d14ca7b02847e72b3cb421bc/README.md#in-game-verification"
    )
    horizontal_hu_s: int = 275
    fixed_gap_ms: float = 16
    n_per_fall: int = 8000
    by_fall_hu_s: tuple[FallBand, ...]
    approx_fall_hu_s: int = 256
    n_per_gap: int = 5000
    by_gap_ms: tuple[StudyBand, ...]


class Crossing(BaseModel, frozen=True):
    distance_hu: int
    elapsed_s: tuple[float, float]
    extra_s: tuple[float, float]  # relative to the fastest sample at this distance


class RejumpTiming(BaseModel, frozen=True):
    """Forward from rest, first contact at t96, second jump at t96 + delay."""

    source: str = (
        "https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.2/"
        "tests/fixtures/rejump.csv"
    )
    reference: Literal["fastest_observed_at_each_distance"] = "fastest_observed_at_each_distance"
    protocol: Literal["forward_from_rest_second_jump_delay"] = "forward_from_rest_second_jump_delay"
    map_name: str = "de_mirage"
    weapon: str = "ak47"
    posture: str = "stand"
    build: str = "2000955"
    tick_hz: int = 64
    delay_ticks: tuple[int, int] = (0, 19)
    conditions: int = 20
    repeats: int = 3
    crossings: tuple[Crossing, ...]


class JumpUncertainty(BaseModel, frozen=True):
    scope: Literal["if_rejump_after_landing"] = "if_rejump_after_landing"
    included_in_total: Literal[False] = False
    route_error_s: None = None
    study: JumpStudy
    timing: RejumpTiming | None = None


def _band(*rows: tuple[float, float, float]) -> StudyBand:
    settings, perfect, retained = zip(*rows, strict=True)
    return StudyBand(
        points=settings,
        perfect_pct=(min(perfect), max(perfect)),
        retained_pct=(min(retained), max(retained)),
    )


def _fall(*rows: tuple[float, float, float]) -> FallBand:
    band = _band(*rows)
    # Rationalized form of 1000 * (v - sqrt(v² - 4g)) / g, g = 800 hu/s².
    times = [4000 / (v + sqrt(v * v - 3200)) for v in band.points]
    return FallBand(**band.model_dump(), last_two_hu_ms=(min(times), max(times)))


# Author's two independent measured sweeps. Never pool the shared 256 hu/s, 16 ms setting.
_STUDY = JumpStudy(
    by_fall_hu_s=(
        _fall((100, 52.4, 72.9), (128, 53.5, 74.1), (160, 53.2, 73.9)),
        _fall((200, 52.2, 69.5), (256, 49.2, 62.9), (300, 48.3, 60.4)),
        _fall((400, 42.3, 52.5), (512, 40.5, 48.7)),
        _fall((600, 40.6, 48.6), (800, 42.3, 48.2), (1000, 42.6, 47.9)),
    ),
    by_gap_ms=(
        _band((15.5, 0.0, 0.0), (15.7, 16.1, 20.5)),
        _band((16, 48.8, 62.9), (17, 46.2, 59.6), (18, 44.3, 56.3), (20, 39.1, 50.6)),
        _band((23.4, 32.9, 43.1), (26, 30.2, 37.9), (31.25, 24.4, 31.8)),
    ),
)

# First post-contact crossing ticks across all 60 runs. Rebuilt from the archive in tests.
_TIMING = RejumpTiming(
    crossings=tuple(
        Crossing(distance_hu=d, elapsed_s=(lo / 64, hi / 64), extra_s=(0, (hi - lo) / 64))
        for d, lo, hi in ((16, 5, 7), (32, 10, 14), (48, 15, 20), (64, 20, 27), (80, 24, 33))
    )
)
_STUDY_ONLY = JumpUncertainty(study=_STUDY)
_WITH_TIMING = JumpUncertainty(study=_STUDY, timing=_TIMING)


def jump_uncertainty(r: AtlasResult) -> JumpUncertainty | None:
    """Terrain flags only suggest where the player might choose to jump again."""
    if (
        r.status != "ok"
        or r.action in ("hold_angle", "flash_support")
        or r.distance_to_goal_hu <= 0
        or not (r.num_jumps or r.num_drops)
    ):
        return None
    if r.weapon == _TIMING.weapon and r.posture == _TIMING.posture and r.action == "rifle_move":
        return _WITH_TIMING
    return _STUDY_ONLY

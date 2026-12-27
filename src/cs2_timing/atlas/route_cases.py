"""Exact, held-out controls. Never interpolate a measured shot at a different input."""

from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, model_validator

from cs2_timing.types import Vec3

from .evidence import BUILD, fingerprint
from .robustness import quantile
from .rollout import PLANNING_MARGIN_S
from .schema import AtlasResult, RouteCoverage

STUDIES = {"H": 48, "K": 12, "L": 20, "T": 42, "U": 24, "Q": 20}


class RecordedAttempt(BaseModel):
    folder: str
    rep: int
    first_server_tick: int
    initial_clip: int
    los_s: float | None
    ready_s: float | None
    discharge_s: float | None
    strict: bool
    reason: str
    shot_point: Vec3 | None
    longest_visible_ticks: int

    @model_validator(mode="after")
    def ordered(self):
        if self.strict != (self.reason == "verified"):
            raise ValueError("conflicting shot label")
        if self.ready_s is not None and (
            self.los_s is None or self.ready_s < self.los_s
        ):
            raise ValueError("ready before LOS")
        if self.strict and (
            self.ready_s is None
            or self.discharge_s is None
            or self.discharge_s - self.ready_s < 6 / 64
            or self.shot_point is None
        ):
            raise ValueError("missing shot evidence")
        return self


class CaseOutcome(BaseModel):
    predicted_los_s: float | None
    predicted_ready_s: float | None
    predicted_shot_s: float | None
    window: Literal[
        "supported", "lost_line", "sensitive", "budget_limited", "untested", "no_window"
    ]
    conservative_shot_s: float | None
    offsets_tested: int
    offsets_survived: int
    attempts: list[RecordedAttempt]
    repeatable: bool

    @model_validator(mode="after")
    def checked(self):
        if [r.rep for r in self.attempts] != [0, 1, 2]:
            raise ValueError("incomplete repeat sequence")
        if not 0 <= self.offsets_survived <= self.offsets_tested <= 8:
            raise ValueError("invalid counterfactual counts")
        if self.window == "lost_line" and (
            self.offsets_survived or self.offsets_tested != 8
        ):
            raise ValueError("missing geometric evidence")
        expected = None if self.window == "lost_line" else self.predicted_shot_s
        if self.conservative_shot_s != expected:
            raise ValueError("inconsistent conservative opportunity")
        times = [r.discharge_s for r in self.attempts if r.strict]
        if self.repeatable != (
            len(times) == 3 and max(times) - min(times) <= PLANNING_MARGIN_S
        ):
            raise ValueError("invalid repeatability")
        return self


class RouteCase(BaseModel):
    code: str
    cohort: Literal["H", "T", "K", "L", "U", "Q"]
    condition: str
    map_name: str
    build: str
    origin: Vec3
    target: Vec3
    budget_ticks: int
    deadline_s: float
    offset_xy: tuple[float, float]
    realized_start: Vec3
    velocity: Vec3
    yaw_deg: float
    heading_ticks: int
    crouch_ticks: int
    brake_lag_ticks: int
    outcomes: dict[str, CaseOutcome]
    query_roles: dict[str, str | None] | None = None


def measured_case(result: AtlasResult, code: str) -> RouteCase:
    """Get a single, already executed perturbation of an exact baseline query."""
    from .trajectory import _load

    book = result.route_comparison
    if (
        not book
        or book.build != BUILD
        or tuple(result.start_pos) != book.origin
        or tuple(result.end_pos) != book.target
    ):
        raise ValueError("No matching measured study for this query")
    token = code.strip().upper()
    key = fingerprint(result.map_name, [book.origin], book.target, "default")
    data = _load(Path(__file__).with_name("robust_cases.json"), key + "/" + token)
    if not data:
        raise ValueError(
            "Unmeasured condition. Use H00-H47, K00-K11, L00-L19, T00-T41, U00-U23 or Q00-Q19"
        )
    sample = RouteCase.model_validate(data)
    if (
        sample.code != token
        or not token.startswith(sample.cohort)
        or sample.build != BUILD
        or sample.map_name != result.map_name
        or sample.origin != book.origin
        or sample.target != book.target
        or sample.budget_ticks != book.budget_ticks
        or sample.deadline_s != book.deadline_s
    ):
        raise ValueError("Unmatched measured input")
    expected = set(book.candidates)
    if sample.cohort in ("T", "U"):
        if book.timing_study is None:
            raise ValueError("Missing timing study")
        extra = set(book.timing_study.candidates)
        expected = extra if sample.cohort == "T" else expected | extra
    if sample.cohort == "Q":
        roles = sample.query_roles
        if (
            not roles
            or set(roles) != {"reference", "nominal", "filtered", "supported"}
            or roles["reference"] != f"paired_{book.objectives.actual_fastest}"
            or len(sample.outcomes) != 4
            or any(v not in sample.outcomes for v in roles.values() if v is not None)
        ):
            raise ValueError("Missing command comparison")
        return sample
    if set(sample.outcomes) != expected:
        raise ValueError("Partial candidate pool")
    return sample


class BrakeSweep(BaseModel):
    """Six otherwise identical inputs with measured brake delays 0..5."""

    codes: list[str]
    pattern: str
    last_consecutive_tick: int | None


class MeasuredEnvelope(BaseModel):
    validation: RouteCoverage
    by_axis: dict[str, RouteCoverage]
    median_s: float | None
    p95_s: float | None
    worst_s: float | None
    time_for_90pct_s: float | None
    raw_fp: int
    raw_fn: int
    conservative_fp: int
    conservative_fn: int
    brake_sweeps: list[BrakeSweep]


class MeasuredStudy(BaseModel):
    """Evidence for the requested study alone. Never select a winner on holdout data."""

    cohort: str
    map_name: str
    build: str
    deadline_s: float
    budget_ticks: int
    query_roles: dict[str, str | None] | None
    candidates: dict[str, MeasuredEnvelope]


def _brake_sweeps(cases, tag):
    groups = defaultdict(dict)
    for s in cases:
        if not (s.condition.startswith("operation/brake_") or s.cohort == "U"):
            continue
        key = (
            s.offset_xy,
            s.realized_start,
            s.velocity,
            s.yaw_deg,
            s.heading_ticks,
            s.crouch_ticks,
        )
        if s.brake_lag_ticks in groups[key]:
            raise ValueError("duplicate brake delay within one background")
        groups[key][s.brake_lag_ticks] = s
    result = []
    for grid in groups.values():
        # Do not infer unobserved delays from a partial experiment.
        if set(grid) != set(range(6)):
            continue
        pattern = "".join(str(int(grid[i].outcomes[tag].repeatable)) for i in range(6))
        limit = (pattern + "0").index("0") - 1
        result.append(
            BrakeSweep(
                codes=[grid[i].code for i in range(6)],
                pattern=pattern,
                last_consecutive_tick=limit if limit >= 0 else None,
            )
        )
    return sorted(result, key=lambda s: s.codes[0])


def _coverage(cases, tag, deadline_s):
    rows = {s.code: s.outcomes[tag] for s in cases}
    shots = [a.discharge_s for r in rows.values() for a in r.attempts if a.strict]
    times = {
        k: max(a.discharge_s for a in r.attempts)
        for k, r in rows.items()
        if r.repeatable
    }
    return RouteCoverage(
        conditions=len(rows),
        passed=len(times),
        attempts=sum(len(r.attempts) for r in rows.values()),
        successes=len(shots),
        on_time=sum(t <= deadline_s for t in shots),
        on_time_passed=sum(t <= deadline_s for t in times.values()),
        missed=[k for k in rows if k not in times],
        completion_by_case_s=times,
    )


def measured_study(result: AtlasResult, cohort: str) -> MeasuredStudy:
    """Read all matched repeats, keeping fixed controls out of unseen denominators."""
    code = cohort.strip().upper()
    if code == "B":
        raise ValueError(
            "Mirage study B has simulated controls only, no server outcomes"
        )
    if code not in STUDIES:
        raise ValueError("Choose an archived study: H, K, L, T, U or Q")
    cases = [measured_case(result, f"{code}{i:02d}") for i in range(STUDIES[code])]
    first = cases[0]
    by_axis = defaultdict(list)
    for s in cases:
        if (
            s.query_roles != first.query_roles
            or s.outcomes.keys() != first.outcomes.keys()
        ):
            raise ValueError("changed candidates in matched study")
        group, _, name = s.condition.partition("/")
        axis = name.split("_")[0] if group == "operation" else group
        by_axis[axis].append(s)
    profiles = {}
    for tag in first.outcomes:
        stats = _coverage(cases, tag, first.deadline_s)
        pairs = [(s.outcomes[tag], a) for s in cases for a in s.outcomes[tag].attempts]
        times = sorted(a.discharge_s for _, a in pairs if a.strict)
        profiles[tag] = MeasuredEnvelope(
            validation=stats,
            by_axis={
                k: _coverage(v, tag, first.deadline_s) for k, v in by_axis.items()
            },
            median_s=quantile(times, 0.5),
            p95_s=quantile(times, 0.95),
            worst_s=max(times, default=None),
            time_for_90pct_s=stats.time_for_coverage(90),
            raw_fp=sum(
                o.predicted_shot_s is not None and not a.strict for o, a in pairs
            ),
            raw_fn=sum(o.predicted_shot_s is None and a.strict for o, a in pairs),
            conservative_fp=sum(
                o.conservative_shot_s is not None and not a.strict for o, a in pairs
            ),
            conservative_fn=sum(
                o.conservative_shot_s is None and a.strict for o, a in pairs
            ),
            brake_sweeps=_brake_sweeps(cases, tag),
        )
    return MeasuredStudy(
        cohort=code,
        map_name=first.map_name,
        build=first.build,
        deadline_s=first.deadline_s,
        budget_ticks=first.budget_ticks,
        query_roles=first.query_roles,
        candidates=profiles,
    )

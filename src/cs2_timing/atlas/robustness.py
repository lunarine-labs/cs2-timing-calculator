"""Paired route selection. Never certify a bullet from a simulated window."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import comb, isfinite
from statistics import median

from .rollout import PLANNING_MARGIN_S


@dataclass(frozen=True)
class ShotScreen:
    status: str
    tested: int
    survived: int
    nominal_s: float | None

    @property
    def filtered_s(self):
        """A veto of a fragile window; untested routes remain explicitly labelled."""
        return self.nominal_s if self.status in ("consistent", "untested") else None


PHASES = tuple(i / 8 for i in range(-4, 5) if i)


def screen_shot(
    nominal_s: float | None, shifts: Mapping[float, bool | None]
) -> ShotScreen:
    """Refuse a positive when at most half of the supported approaches work.

    None means that the shifted player volume had no valid flat support.
    Require both sides and at least half of the probes. Preserve missing
    measurements as unknown; a lack of probes is not positive evidence.
    """
    if nominal_s is not None and not (isfinite(nominal_s) and nominal_s > 0):
        raise ValueError("invalid nominal opportunity")
    if shifts and set(shifts) != set(PHASES):
        raise ValueError("expected all eight longitudinal offsets")
    valid = {k: v for k, v in shifts.items() if v is not None}
    if any(type(v) is not bool for v in valid.values()):
        raise ValueError("expected Boolean outcomes")
    n = len(valid)
    wins = sum(valid.values())
    if nominal_s is None:
        state = "no_window"
    elif n < 4 or not min(valid) < 0 < max(valid):
        state = "untested"
    elif wins * 2 <= n:
        state = "fragile"
    else:
        state = "consistent"
    return ShotScreen(state, n, wins, nominal_s)


@dataclass(frozen=True)
class Attempt:
    """A matched replay. condition identifies realized controls, not the route."""

    route: str
    condition: str
    replicate: int
    group: str
    budget: int
    opportunity_s: float | None
    fired_s: float | None
    verified: bool
    # For cross-cohort evaluation require an identity derived from realized
    # controls, so simply renaming development case D01 to H01 cannot pass.
    scenario: str | None = None


@dataclass(frozen=True)
class Profile:
    route: str
    conditions: int
    passed: int
    attempts: int
    successes: int
    operation_passed: int
    start_passed: int
    nominal_prediction_s: float | None
    nominal_observed_s: float | None
    p95_s: float | None
    worst_s: float | None
    repeatable: bool


def paired_groups(attempts: Iterable[Attempt], repeats=3):
    """Abort a comparison on missing, duplicate, invalid or unequal cells."""
    if not isinstance(repeats, int) or repeats < 3:
        raise ValueError("need at least three repeats")
    matrix = defaultdict(lambda: defaultdict(dict))
    budget = None
    groups = {}
    for a in attempts:
        if (
            not a.condition
            or not a.route
            or not a.group
            or type(a.verified) is not bool
        ):
            raise ValueError("missing identity or outcome")
        if type(a.replicate) is not int or not 0 <= a.replicate < repeats:
            raise ValueError("invalid repeat index")
        if budget is None:
            budget = a.budget
        if not isinstance(budget, int) or budget < 1 or a.budget != budget:
            raise ValueError("unequal budget")
        if a.verified and a.fired_s is None:
            raise ValueError("unobserved discharge")
        for t in (a.fired_s, a.opportunity_s):
            if t is not None and (not isfinite(t) or not 0 < t <= budget / 64):
                raise ValueError("event outside observation")
        if groups.setdefault(a.condition, a.group) != a.group:
            raise ValueError("unmatched condition")
        row = matrix[a.route][a.condition]
        if a.replicate in row:
            raise ValueError("duplicate repeat")
        row[a.replicate] = a
    if not matrix:
        raise ValueError("no candidates")
    for cases in matrix.values():
        if set(cases) != set(groups):
            raise ValueError("different conditions")
        for series in cases.values():
            if set(series) != set(range(repeats)):
                raise ValueError("missing repeat")
            if len({a.opportunity_s for a in series.values()}) != 1:
                raise ValueError("inconsistent forecast")
    return matrix


def passed(cell):
    values = [r.fired_s for r in cell.values() if r.verified]
    return bool(
        values
        and len(values) == len(cell)
        and max(values) - min(values) <= PLANNING_MARGIN_S
    )


def summarize_cases(route, cases):
    truth = [a for cell in cases.values() for a in cell.values()]
    shots = sorted(a.fired_s for a in truth if a.verified)
    good = {k for k, v in cases.items() if passed(v)}
    nominal = cases.get("nominal", {})
    expected = nominal[0].opportunity_s if nominal else None
    ok = "nominal" in good
    actual = median(a.fired_s for a in nominal.values()) if ok else None

    def count(group):
        return sum(cases[k][0].group == group for k in good)

    return Profile(
        route,
        len(cases),
        len(good),
        len(truth),
        len(shots),
        count("operation"),
        count("origin"),
        expected,
        actual,
        quantile(shots, 0.95),
        max(shots, default=None),
        ok,
    )


def quantile(events, p):
    """Linearly interpolated quantile on a sorted list of event times."""
    if not events:
        return None
    h = (len(events) - 1) * p
    low = int(h)
    return events[low] + (h - low) * (
        events[min(low + 1, len(events) - 1)] - events[low]
    )


@dataclass(frozen=True)
class Choice:
    theoretical_fastest: str | None
    actual_fastest: str | None
    stability_first: str | None
    profiles: dict[str, Profile]


def choose_routes(attempts: Iterable[Attempt], repeats=3) -> Choice:
    """Choose once on development conditions, never on acceptance runs."""
    matrix = paired_groups(attempts, repeats)
    if not all("nominal" in cells for cells in matrix.values()):
        raise ValueError("missing nominal control")
    profiles = {r: summarize_cases(r, c) for r, c in sorted(matrix.items())}
    theoretical = min(
        (
            (p.nominal_prediction_s, p.route)
            for p in profiles.values()
            if p.nominal_prediction_s is not None
        ),
        default=(None, None),
    )[1]
    repeated = [p for p in profiles.values() if p.repeatable]
    if not repeated:
        return Choice(theoretical, None, None, profiles)
    best = min(repeated, key=lambda p: (p.nominal_observed_s, p.route))
    eligible = [
        p
        for p in repeated
        if p.nominal_observed_s - best.nominal_observed_s <= PLANNING_MARGIN_S
    ]
    # Refuse a slower recommendation without more full passes AND a
    # larger operating envelope. Do not sacrifice start-offset coverage.
    different = [
        p
        for p in eligible
        if p.passed > best.passed
        and p.operation_passed > best.operation_passed
        and p.start_passed >= best.start_passed
        and p.successes > best.successes
    ]
    stable = min(
        different,
        key=lambda p: (
            -p.passed,
            -p.operation_passed,
            -p.successes,
            p.p95_s,
            p.nominal_observed_s,
            p.route,
        ),
        default=best,
    )
    return Choice(theoretical, best.route, stable.route, profiles)


def contrast(attempts: Iterable[Attempt], primary: str, reference: str, repeats=3):
    """Paired differences. Repeating a command three times adds no independent votes."""
    mat = paired_groups(attempts, repeats)
    left, right = mat[primary], mat[reference]
    if "nominal" in left:
        raise ValueError("validation must use separate perturbations")
    a, b = summarize_cases(primary, left), summarize_cases(reference, right)
    better = [k for k in left if passed(left[k]) and not passed(right[k])]
    worse = [k for k in left if passed(right[k]) and not passed(left[k])]
    n = len(better) + len(worse)
    tail = sum(comb(n, k) for k in range(min(len(better), len(worse)) + 1)) / 2**n
    return {
        "wins": better,
        "losses": worse,
        "concordant": len(left) - n,
        "paired_sign_p": min(1.0, 2 * tail),
        "replicated_advantage": (
            a.successes > b.successes
            and a.passed > b.passed
            and a.operation_passed > b.operation_passed
            and a.start_passed >= b.start_passed
        ),
    }


@dataclass(frozen=True)
class WindowRisk:
    """Keep timing sensitivity distinct from complete loss of geometric support."""

    reason: str
    screened_s: float | None
    active_at_cutoff: int
    closed: int


def assess_window(screen: ShotScreen, endings: Mapping[float, str]) -> WindowRisk:
    """Second, independent check. A budget cutoff is not an occlusion.

    Each entry describes a nonzero forward/backward displacement, not the
    original prediction. Only unanimous loss in eight supported
    branches can withdraw a nominal opportunity from the conservative list.
    """
    if endings and set(endings) != set(PHASES):
        raise ValueError("incomplete terminal evidence")
    terms = list(endings.values())
    if set(terms) - {"fired", "cutoff", "occluded", "visible", "unknown"}:
        raise ValueError("unexpected branch outcome")
    if (
        len(terms) - terms.count("unknown") != screen.tested
        or terms.count("fired") != screen.survived
    ):
        raise ValueError("terminal evidence disagrees with the simulated branches")
    closed = terms.count("occluded")
    active = terms.count("cutoff")
    if screen.nominal_s is None:
        reason = "no_window"
    elif screen.tested != len(PHASES):
        reason = "untested"
    elif closed == len(PHASES):
        reason = "lost_line"
    elif active:
        reason = "budget_limited"
    elif screen.survived != len(PHASES):
        reason = "sensitive"
    else:
        reason = "supported"
    return WindowRisk(
        reason, None if reason == "lost_line" else screen.nominal_s, active, closed
    )


@dataclass(frozen=True)
class Evaluation:
    """Preselected objectives, measured holdout profiles and any slower recommendation."""

    development: Choice
    validation: dict[str, Profile]
    stability_first: str | None
    evidence: str
    comparison: dict | None


def evaluate_routes(
    development: Iterable[Attempt], validation: Iterable[Attempt], repeats=3
) -> Evaluation:
    """Assess the selected plans without ever re-ranking on holdout outcomes.

    Supply attempts from one query, build and controller family. The same
    realized start and controls must use the same scenario key in both sets.
    """
    dev, test = list(development), list(validation)
    design = choose_routes(dev, repeats)
    experiment = paired_groups(test, repeats)
    if set(design.profiles) != set(experiment) or dev[0].budget != test[0].budget:
        raise ValueError("different candidates or time budget")

    def identities(rows):
        observed = {}
        for item in rows:
            if (
                not item.scenario
                or observed.setdefault(item.condition, item.scenario) != item.scenario
            ):
                raise ValueError("missing or unequal scenario key")
        if len(set(observed.values())) != len(observed):
            raise ValueError("duplicate scenario under different names")
        return set(observed.values())

    if identities(dev) & identities(test) or any(
        r.condition == "nominal" for r in test
    ):
        raise ValueError("validation reuses the development set")
    profiles = {
        tag: summarize_cases(tag, cells) for tag, cells in sorted(experiment.items())
    }
    best, candidate = design.actual_fastest, design.stability_first
    check = None
    if candidate is None:
        state = "no_eligible_route"
    elif candidate == best:
        state = "same_route"
    else:
        check = contrast(test, candidate, best, repeats)
        state = "replicated" if check["replicated_advantage"] else "unconfirmed"
    return Evaluation(
        design, profiles, None if state == "unconfirmed" else candidate, state, check
    )

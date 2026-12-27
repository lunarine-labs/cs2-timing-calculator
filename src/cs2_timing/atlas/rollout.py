"""Compare independent command simulations without granting them observed status."""

import math
from collections.abc import Iterable

from .schema import ContinuousForecast, EventRanges

# Decision scale on the fixed AK movement protocol, not a network latency
# measurement or a statistical guarantee. Keep original unrounded events.
PLANNING_MARGIN_S = 0.20


def planning_ranges(forecast: ContinuousForecast, limit: int) -> EventRanges | None:
    if forecast.status == "unsupported" or forecast.los_s is None:
        return None
    result = EventRanges(margin_s=PLANNING_MARGIN_S)
    for name in ("los", "threshold", "shot"):
        t = getattr(forecast, name + "_s")
        if t is None:
            continue
        if not math.isfinite(t) or not 0 < t <= limit / 64:
            raise ValueError("invalid event time")
        upper = t + PLANNING_MARGIN_S
        setattr(result, name + "_s", (max(1 / 64, t - PLANNING_MARGIN_S), upper))
        if upper > limit / 64:
            result.crosses_budget.append(name)
    return result


def summarize_rollout(rows, limit: int, *, interaction=False) -> ContinuousForecast:
    """Input is one simulator trace as typed records. Tick indices start at zero.

    Stopping on an out-of-world trace cannot qualify as a successful route.
    "ready" in the raw trace is controller state, not a gun observation.
    """
    if not rows or not isinstance(limit, int) or len(rows) > limit:
        raise ValueError("empty or over-budget trace")
    first = threshold = shot = None
    stance = 0
    uncertain = False
    for i, row in enumerate(rows):
        if row.t != i or (row.id, row.variant) != (rows[0].id, rows[0].variant):
            raise ValueError("mixed or discontinuous rollout")
        if not all(
            math.isfinite(v)
            for v in (
                row.x,
                row.y,
                row.z,
                row.vx,
                row.vy,
                row.vz,
                row.head,
                row.chest,
                row.shot,
                row.wp,
                row.keys,
            )
        ):
            raise ValueError("non-finite simulation")
        if any(type(flag) is not bool for flag in (row.stuck, row.ground, row.ladder)):
            raise ValueError("untyped collision state")
        if any(r != -1 and not 0 <= r <= 1 for r in (row.head, row.chest)):
            raise ValueError("invalid ray fraction")
        if shot is None and row.stuck:
            uncertain = True
        visible = row.head == 1 or row.chest == 1
        if first is None and visible:
            first = i
        if (
            visible
            and row.ground
            and not row.ladder
            and math.hypot(row.vx, row.vy) <= 73.1
        ):
            if threshold is None:
                threshold = i
            if shot is None and row.shot == i and row.keys & 1 and stance >= 6:
                shot = i
            stance += 1
        else:
            stance = 0

    def point(t):
        if t is None:
            return None
        r = rows[t]
        return (r.x, r.y, r.z)

    def seconds(t):
        return (t + 1) / 64 if t is not None else None

    status = (
        "unsupported"
        if uncertain
        else "shot_window"
        if shot is not None
        else "visible_only"
        if first is not None
        else "timeout"
        if len(rows) == limit
        else "stalled"
    )
    forecast = ContinuousForecast(
        model=rows[0].variant,
        status=status,
        los_s=seconds(first),
        threshold_s=seconds(threshold),
        shot_s=seconds(shot),
        first_point=point(first),
        shot_point=point(shot),
        last_waypoint=rows[-1].wp,
        ticks=len(rows),
        door_motion=interaction,
    )
    forecast.planning = planning_ranges(forecast, limit)
    return forecast


def best_rollouts(
    candidates: Iterable[tuple[str, ContinuousForecast]],
    count: int = 3,
    *,
    separation=0.0,
) -> list[str]:
    """Rank simulated shot windows within one query and budget, before any trial."""
    if count < 1 or separation < 0 or not math.isfinite(separation):
        raise ValueError("invalid shortlist")
    pool = [
        (row.shot_s, name, row)
        for name, row in candidates
        if row.status == "shot_window"
        and row.shot_s is not None
        and row.shot_point is not None
    ]
    if len({name for _, name, _ in pool}) != len(pool):
        raise ValueError("ambiguous candidate ID")
    for time, _, forecast in pool:
        if not 0 < time <= forecast.ticks / 64 or not all(
            map(math.isfinite, forecast.shot_point)
        ):
            raise ValueError("inconsistent shot window")
    picked = {}
    for _, name, row in sorted(pool, key=lambda item: item[:2]):
        if any(
            math.dist(row.shot_point, q.shot_point) < separation
            for q in picked.values()
        ):
            continue
        picked[name] = row
        if len(picked) >= count:
            break
    return list(picked)

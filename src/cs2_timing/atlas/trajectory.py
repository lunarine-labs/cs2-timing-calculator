"""Experimental rerouting conditioned on observed contact and full execution tracks."""

import json
from functools import lru_cache
from heapq import heappop, heappush
from itertools import pairwise
from math import dist
from pathlib import Path

from cs2_timing.geometry import find_first_los_along_path
from cs2_timing.geometry.navigation import _smooth_waypoints


def clearance(a, b, point):
    """Distance to the failed approach in 3D (another floor is not the same obstacle)."""
    v = [q - p for p, q in zip(a, b, strict=True)]
    dot = sum((x - y) * d for x, y, d in zip(point, a, v, strict=True))
    w = min(1.0, max(0.0, dot / max(1e-10, sum(d * d for d in v))))
    return dist(point, [x + w * d for x, d in zip(a, v, strict=True)])


def bypass(ctx, start, target, contact, radius):
    """Local exclusion for this proposal only. Never mutate NavMesh connectivity."""
    source, goal = (
        int(ctx.area_ids[ctx.nearest_area_index(p)]) for p in (start, target)
    )
    queue = [(0.0, 0.0, source)]
    costs = {source: 0.0}
    parent = {}
    while queue:
        _, g, i = heappop(queue)
        if g > costs[i]:
            continue
        if i == goal:
            nodes = []
            while i != source:
                nodes.append(i)
                i = parent[i]
            raw = (
                [start] + [ctx.area_centroid(n) for n in reversed(nodes[1:])] + [target]
            )
            smooth = _smooth_waypoints(ctx, raw)
            return (
                smooth
                if all(clearance(a, b, contact) > radius for a, b in pairwise(smooth))
                else raw
            )
        a = start if i == source else ctx.area_centroid(i)
        for n in ctx.nav.area(i)["connections"]:
            b = target if n == goal else ctx.area_centroid(n)
            if b is None or g + dist(a, b) >= costs.get(n, float("inf")):
                continue
            if clearance(a, b, contact) <= radius:
                continue
            costs[n] = g + dist(a, b)
            parent[n] = i
            heappush(queue, (costs[n] + dist(b, target), costs[n], n))
    return []


def proposals(ctx, start, target, contact, corridors):
    """Rank distinct pre-LOS approaches. Cost is a screening estimate only."""
    seen = set()
    paths = list(corridors)
    for radius in (24, 48, 96):
        paths.append((f"avoid{radius}", bypass(ctx, start, target, contact, radius)))
    for via, points in paths:
        if not points:
            continue
        prefix, _ = find_first_los_along_path(ctx, points, target)
        if len(prefix) < 2:
            continue
        key = tuple(tuple(round(v, 3) for v in p) for p in prefix)
        if key in seen:
            continue
        seen.add(key)
        # Compare both the reference height and the vertical extent of a failed jump.
        near = min(
            clearance(a, b, (contact[0], contact[1], contact[2] + dz))
            for a, b in pairwise(prefix)
            for dz in (-72, -36, 0, 36, 72)
        )
        yield via, points, prefix, near


@lru_cache(maxsize=4)
def _registry(path, stamp):
    # Cache immutable per-query data. Controls contain arbitrary nested lists
    # which validation alone can share with an earlier caller.
    book = json.loads(path.read_text(encoding="utf8"))
    return {
        k: json.dumps(rows, separators=(",", ":"), allow_nan=False)
        for k, rows in book.items()
    }


def _load(path, key):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return []
    batch = _registry(path, (stat.st_mtime_ns, stat.st_size)).get(key)
    return json.loads(batch) if batch is not None else []


def route_comparison(ctx, actor, target, action, query):
    """Only show a matched experiment at its tested origin and target."""
    from .evidence import BUILD, compatible, fingerprint
    from .schema import RouteComparison

    if query.route_mode != "fastest_los" or not compatible(
        ctx, actor, action, query.stop_mode, query.goal_mode, query.target_crouching, False
    ):
        return None
    # Normally callers can snap coordinates to the nearest walkable point.
    # A different physical origin must not silently borrow a measured profile.
    for request, point in ((query.start, actor.pos), (query.end, target)):
        if isinstance(request, str):
            if "," not in request:
                continue
            request = tuple(map(float, request.split(",")))
        if tuple(request) != tuple(point):
            return None
    key = fingerprint(ctx.map_name, [actor.pos], target, ctx.visibility_state)
    entry = _load(Path(__file__).with_name("robust_trials.json"), key)
    # The fingerprint normalizes coordinates for historical archives. It can
    # select a nearby entry, so check the unrounded endpoints before display.
    if (not entry or entry["build"] != BUILD
            or tuple(entry.get("origin", ())) != tuple(actor.pos)
            or tuple(entry.get("target", ())) != tuple(target)):
        return None
    return RouteComparison.model_validate(entry)


def observed_search(ctx, actor, target, action, query):
    """Rank only exact, same-build observed executions. Never change DAG timings."""

    from .evidence import compatible, fingerprint
    from .schema import ExecutedRoute

    if not compatible(
        ctx,
        actor,
        action,
        query.stop_mode,
        query.goal_mode,
        query.target_crouching,
        False,
    ):
        return []
    key = fingerprint(ctx.map_name, [actor.pos], target, ctx.visibility_state)
    registry = Path(__file__).with_name("contact_trials.json")
    rows = [ExecutedRoute(**item) for item in _load(registry, key)]
    previous = {r.trial: r for r in rows}
    for item in _load(registry.with_name("continuous_trials.json"), key):
        if item["trial"] in previous:
            ref = previous[item["trial"]]
            # Coordinates alone do not identify a controller or its time limit.
            if (
                ref.budget_ticks == item["budget_ticks"]
                and ref.controls == item["controls"]
                and ref.waypoints == list(map(tuple, item["waypoints"]))
            ):
                overlay = ExecutedRoute(**item)
                ref.forecast = overlay.forecast
                ref.threshold_s = overlay.threshold_s
                ref.repeatability = overlay.repeatability
                ref.perturbation_of = overlay.perturbation_of
                ref.prospective_forecast = overlay.prospective_forecast
        else:
            rows.append(ExecutedRoute(**item))
    if query.route_mode == "direct":
        rows = [r for r in rows if r.via == "direct"]
    rows.sort(
        key=lambda r: (
            r.status != "repeat_verified",
            r.shot_s if r.shot_s is not None else float("inf"),
            r.trial,
        )
    )
    select_observed(rows)
    return rows


def select_observed(rows):
    """Prefer demonstrated robustness among strictly repeatable close finishes."""
    from .rollout import PLANNING_MARGIN_S

    available = {r.trial for r in rows}
    eligible = []
    for row in rows:
        row.selected = False
        row.near_fastest = False
        if row.equivalent_to not in available:
            row.equivalent_to = None
        if (
            not row.equivalent_to
            and not row.perturbation_of
            and row.successes == row.attempts >= 3
            and row.shot_s is not None
            and row.status == "repeat_verified"
        ):
            eligible.append(row)
    if not eligible:
        return
    fastest = min(row.shot_s for row in eligible)
    for row in rows:
        row.near_fastest = bool(
            not row.perturbation_of
            and row.shot_s is not None
            and (
                row.status == "repeat_verified"
                or row.repeatability
                and row.repeatability.within_tolerance
            )
            and abs(row.shot_s - fastest) <= PLANNING_MARGIN_S
        )

    def priority(row):
        span = row.repeatability
        # A failed offset is evidence against robustness. Untested
        # alternatives remain unknown. No counter or label changes status.
        sensitivity = 1
        if span and span.perturbations_tested:
            sensitivity = (
                0
                if span.perturbations_within_tolerance == span.perturbations_tested
                else 2
            )
        return sensitivity, row.shot_s, row.trial

    min((row for row in eligible if row.near_fastest), key=priority).selected = True

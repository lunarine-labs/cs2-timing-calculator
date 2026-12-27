"""Search static first sightlines on a bounded set of navigable corridors.

The route to the target is always retained. Other callouts seed paths, not
required stops. A candidate ends at its first verified sightline, and each
action ranks the same prefixes using its own critical path.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from cs2_timing.geometry import (
    ClassifiedPath,
    MapContext,
    analyze_path_terrain,
    compute_path_waypoints_with_status,
    find_first_los_along_path,
    has_player_los,
)
from cs2_timing.geometry.callouts import list_map_callouts
from cs2_timing.physics.weapons import get_weapon_spec
from cs2_timing.types import PlayerSnapshot, TacticalAction, Vec3

from .action_graph import ScheduledActionGraph, build_action_graph
from .evidence import classify, compatible, records
from .motion import propose_motion
from .schema import Candidate
from .windows import window_trials


@dataclass
class Plan:
    path: ClassifiedPath
    graph: ScheduledActionGraph
    already_los: bool
    full_dist: float
    via: str
    candidate_count: int
    direct_route_s: float | None
    candidates: list[Candidate] = field(default_factory=list)


@lru_cache(maxsize=16)
def _destinations(ctx: MapContext):
    return tuple(
        (str(item["callout"]), item["pos"]) for item in list_map_callouts(ctx.map_name)
    )


@lru_cache(maxsize=64)
def _corridors(ctx: MapContext, start: Vec3):
    routes = []
    for name, end in _destinations(ctx):
        points, _, failed = compute_path_waypoints_with_status(ctx, start, end)
        if not failed and points[0] == start and len(points) > 1:
            routes.append((name, tuple(points)))
    return tuple(routes)


@lru_cache(maxsize=64)
def _arrivals(ctx, start, target):
    """Join two valid NavMesh paths at a callout. Reject loops and snapped endpoints."""
    routes = []
    for via, points in _corridors(ctx, start):
        if points[-1] == target or target in points:
            continue
        tail, _, failed = compute_path_waypoints_with_status(ctx, points[-1], target)
        if failed or tail[0] != points[-1] or tail[-1] != target:
            continue
        path = points + tuple(tail[1:])
        if len(path) == len(set(path)):
            routes.append((via, path))
    return tuple(routes)


def clear_route_cache():
    _corridors.cache_clear()
    _arrivals.cache_clear()
    _prefix.cache_clear()
    _destinations.cache_clear()
    records.cache_clear()
    window_trials.cache_clear()


@lru_cache(maxsize=1024)
def _prefix(ctx, path, target, smoke, crouching, target_crouching):
    points, _ = find_first_los_along_path(
        ctx,
        path,
        target,
        smoke_blocking_direct=smoke,
        observer_crouching=crouching,
        target_crouching=target_crouching,
        stand_after_start=True,
    )
    return tuple(points)


def plan_actions(
    ctx: MapContext,
    actor: PlayerSnapshot,
    target: Vec3,
    actions: Sequence[TacticalAction],
    *,
    goal_mode="first_los",
    stop_mode="counter_strafe",
    route_mode="fastest_los",
    target_crouching=False,
    smoke=False,
    include_motion=False,
    allow_evidence=True,
) -> dict[TacticalAction, Plan]:
    start = actor.pos
    full, distance, failed = compute_path_waypoints_with_status(ctx, start, target)
    failed = failed or full[0] != start or math.dist(full[-1], target) > 4.0
    seen = not smoke and has_player_los(
        ctx, start, target, actor.is_crouching, target_crouching
    )
    los = goal_mode == "first_los"
    stationary = analyze_path_terrain(ctx, [start])
    unavailable = analyze_path_terrain(ctx, [start], used_fallback=True)
    candidates = {}
    corridors = {}
    reasons = {}
    aliases = {}
    unique = {}

    def consider(name, path):
        corridors[name] = path
        prefix = _prefix(
            ctx, tuple(path), target, smoke, actor.is_crouching, target_crouching
        )
        if not prefix:
            reasons[name] = "no_los"
            return
        if prefix in unique:
            aliases[name] = unique[prefix]
            return
        unique[prefix] = name
        candidates[name] = analyze_path_terrain(ctx, prefix)

    if los and seen:
        candidates["direct"] = stationary
    elif not los:
        if not failed:
            candidates["direct"] = analyze_path_terrain(ctx, full)
        if route_mode != "direct" and start != target and any(
            a not in (TacticalAction.HOLD_ANGLE, TacticalAction.FLASH_SUPPORT) for a in actions
        ):
            unique_arrivals = {tuple(full)}
            for via, path in _arrivals(ctx, start, target):
                if path not in unique_arrivals:
                    unique_arrivals.add(path)
                    candidates[via] = analyze_path_terrain(ctx, list(path))
    else:
        if not failed:
            consider("direct", full)
        else:
            reasons["direct"] = "navigation_failed"
        if route_mode == "fastest_los" and any(
            a not in (TacticalAction.HOLD_ANGLE, TacticalAction.FLASH_SUPPORT)
            for a in actions
        ):
            for name, corridor in _corridors(ctx, start):
                consider(name, corridor)
            for name, end in _destinations(ctx):
                if name not in corridors:
                    reasons[name] = "at_start" if start == end else "navigation_failed"

    plans = {}
    for action in actions:
        hold = action == TacticalAction.HOLD_ANGLE
        paths = candidates
        if hold:
            paths = {"stationary": stationary}
        elif action == TacticalAction.FLASH_SUPPORT:
            paths = {"direct": candidates["direct"]} if "direct" in candidates else {}
        choices = []
        direct = None
        audit = []
        check = allow_evidence and compatible(
            ctx, actor, action, stop_mode, goal_mode, target_crouching, smoke
        )
        for via, path in paths.items():
            graph = build_action_graph(
                actor,
                target,
                path.waypoints,
                seen and (los or hold),
                action,
                stop_mode,
                classified_path=path,
            )
            row = classify(ctx, via, corridors.get(via), target, path, graph, check)
            row.waypoints = list(path.waypoints)
            if graph.status == "ok":
                row.predicted_completion_s = graph.critical_path_s
            if not los:
                row.predicted_los_s = None
                if not hold:
                    row.predicted_arrival_s = graph.first_los_s
            if stop_mode == "none" or get_weapon_spec(actor.weapon).slot in ("melee", "utility"):
                row.predicted_ready_s = None
            if include_motion and check and via in corridors:
                propose_motion(ctx, corridors[via], row)
            audit.append(row)
            if via == "direct" and graph.status in ("ok", "unverified_throw"):
                direct = graph.critical_path_s
            if row.status == "rejected" and check:
                continue
            # Prefer supported terrain to a purely inferred climb. Keep the
            # latter as an explicit prediction if it is the only option.
            uncertain = (
                check
                and row.status == "predicted"
                and bool(
                    {
                        "unconfirmed_vertical_link",
                        "unconfirmed_step",
                        "short_los_window",
                        "previously_blocked_approach",
                    }.intersection(row.constraints)
                )
            )
            rank_time = row.predicted_arrival_s if row.predicted_arrival_s is not None else graph.critical_path_s
            choices.append((uncertain, rank_time, path.total_dist_hu, via, path, graph))
        if not hold:
            for name, reason in reasons.items():
                if action != TacticalAction.FLASH_SUPPORT or name == "direct":
                    audit.append(
                        classify(
                            ctx,
                            name,
                            corridors.get(name),
                            target,
                            None,
                            None,
                            check,
                            reason,
                        )
                    )
            for row in list(audit):
                for name, original in aliases.items():
                    if row.via == original and action != TacticalAction.FLASH_SUPPORT:
                        alias = classify(
                            ctx,
                            name,
                            corridors[name],
                            target,
                            paths[original],
                            None,
                            check,
                        )
                        alias.equivalent_to = original
                        alias.predicted_los_s = row.predicted_los_s
                        alias.predicted_ready_s = row.predicted_ready_s
                        alias.predicted_completion_s = row.predicted_completion_s
                        if row.first_loss_hu:
                            alias.constraints.append("short_los_window")
                        alias.first_loss_hu = row.first_loss_hu
                        alias.brake_trigger_hu = row.brake_trigger_hu
                        if include_motion and check:
                            propose_motion(ctx, corridors[name], alias)
                        audit.append(alias)
        if not choices:
            graph = build_action_graph(
                actor,
                target,
                unavailable.waypoints,
                False,
                action,
                stop_mode,
                classified_path=unavailable,
            )
            if any(r.engine_attempts and r.status == "rejected" for r in audit):
                graph.status = "no_executable_candidate"
            elif los and any(r.reason == "no_los" for r in audit):
                graph.status = "no_los"
            choices.append(
                (False, graph.critical_path_s, 0.0, "unreachable", unavailable, graph)
            )
        _, _, _, via, path, graph = min(
            choices, key=lambda c: (c[0], c[1], c[2], c[3] != "direct", c[3])
        )
        for row in audit:
            row.selected = row.via == via and row.status != "rejected"
        plans[action] = Plan(
            path, graph, seen, distance, via, len(paths), direct, audit
        )
    return plans

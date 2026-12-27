"""Controlled route evidence is specific to a build, input policy and corridor."""

import hashlib
import itertools
import json
import math
from functools import lru_cache
from pathlib import Path

from cs2_timing.geometry.engine_visibility import BUILD, trace_many
from cs2_timing.geometry.visibility import CHEST_STAND, EYE_STAND
from cs2_timing.physics.weapons import get_weapon_spec
from cs2_timing.types import TacticalAction

from .windows import ak_brake_trigger, window_trials

REGISTRY = Path(__file__).with_name("route_trials.json")


def fingerprint(level, path, target, state):
    # Equivalent list/tuple coordinates are normalized at sub-millimetre resolution.
    coords = [[round(float(v), 4) for v in p] for p in [*path, target]]
    key = json.dumps([BUILD, level, state, coords], separators=(",", ":"))
    return hashlib.sha256(key.encode()).hexdigest()


@lru_cache(maxsize=1)
def records():
    return json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}


def transition_risk(book, level, corridor, state, goal_distance, exclude=None):
    """Only warn if the candidate still needs the same approach to a stalled waypoint."""
    tested = set()
    for item in book.values():
        index = item.get("blocked_waypoint")
        if (
            not index
            or index >= len(corridor)
            or item["id"] == exclude
            or item["level"] != level
            or item["state"] != state
        ):
            continue
        if item["approach"] in tested:
            continue
        tested.add(item["approach"])
        if item["approach"] != fingerprint(
            level, corridor[:index], corridor[index], state
        ):
            continue
        if (
            sum(math.dist(a, b) for a, b in itertools.pairwise(corridor[: index + 1]))
            <= goal_distance
        ):
            return index
    return None


def compatible(ctx, actor, action, stop_mode, goal_mode, target_crouching, smoke):
    path = getattr(getattr(ctx, "vis", None), "path", None)
    return bool(
        path
        and Path(path).parent.parent.name == BUILD
        and ctx.visibility_state != "mesh_only"
        and action == TacticalAction.RIFLE_MOVE
        and actor.weapon == "ak47"
        and not (
            actor.is_crouching
            or actor.is_walking
            or actor.is_scoped
            or actor.is_reloading
            or actor.reload_remaining_s
            or actor.weapon_deploy_remaining_s
            or actor.flash_blind_remaining_s
        )
        and not any(actor.vel)
        and actor.yaw == 0
        and actor.pitch == 0
        and goal_mode == "first_los"
        and stop_mode == "counter_strafe"
        and not target_crouching
        and not smoke
    )


def constraints(ctx, path):
    tags = set()
    for s in path.segments:
        if s.kind not in ("flat", "ramp_climb"):
            tags.add(s.kind)
        if s.kind == "ladder_climb":
            pair = tuple(
                int(ctx.area_ids[ctx.nearest_area_index(p)]) for p in (s.start, s.end)
            )
            if pair not in ctx.ladder_connected_pairs:
                tags.add("unconfirmed_vertical_link")
        if s.turn_entry_deg > 90:
            tags.add("sharp_turn")
        if s.kind == "ramp_climb" and not s.supported_grade and s.dz_hu > 18:
            tags.add("unconfirmed_step")
    return sorted(tags)


def window_loss(ctx, path, target, graph):
    """Stress the incoming tangent through the upper bound on AK braking travel."""
    stop = next((n.duration_s for n in graph.nodes if n.node_id == "decel_stop"), 0)
    return tangent_loss(ctx, path.waypoints, target, stop)


def tangent_loss(ctx, points, target, stop):
    if not stop or len(points) < 2:
        return None
    a, b = points[-2:]
    length = math.dist(a, b)
    if length < 1e-6:
        return None
    limit = math.ceil(get_weapon_spec("ak47").max_speed * stop)
    starts = []
    for step in range(1, limit + 1):
        x, y, z = (v + (v - u) * step / length for u, v in zip(a, b))
        starts.extend([(x, y, z + EYE_STAND)] * 2)
    ends = [
        (target[0], target[1], target[2] + h) for h in (EYE_STAND, CHEST_STAND)
    ] * limit
    rays = trace_many(ctx, starts, ends, paired=True)
    return next(
        (i + 1 for i in range(limit) if not (rays[2 * i] or rays[2 * i + 1])), None
    )


def classify(ctx, via, corridor, target, path, graph, evidence_enabled, reason=None):
    from .schema import Candidate

    record = {}
    trials = []
    if evidence_enabled and corridor:
        key = fingerprint(ctx.map_name, corridor, target, ctx.visibility_state)
        record = records().get(key, {})
        trials = [t for t in window_trials().get(key, []) if t["via"] == via]
    status = "predicted"
    if record:
        if record["successes"] == 0 and record["attempts"] >= 3:
            reason = reason or (
                "no_ready_window"
                if record["visible"] and record["threshold"] is None
                else "controller_failed_all"
            )
        elif record["repeatable"]:
            status = "repeat_verified"
        elif record["successes"]:
            status = "engine_verified"
    risk = constraints(ctx, path) if path else []
    transition = None
    if evidence_enabled and corridor and path:
        transition = transition_risk(
            records(), ctx.map_name, corridor, ctx.visibility_state, path.total_dist_hu
        )
        if transition:
            risk.append("previously_blocked_approach")
    loss = (
        window_loss(ctx, path, target, graph)
        if evidence_enabled and graph and graph.status == "ok"
        else None
    )
    if loss is not None:
        risk.append("short_los_window")
    if not reason and graph and graph.status != "ok":
        reason = graph.status
    goal = path.waypoints[-1] if path and path.waypoints else None
    return Candidate(
        via=via,
        controller_waypoints=list(corridor) if corridor and (record or trials) else [],
        status="rejected" if reason else status,
        reason=reason,
        constraints=risk,
        execution_trials=trials,
        brake_trigger_hu=ak_brake_trigger()
        if loss and path.segments and path.segments[-1].kind == "flat"
        else None,
        goal_point=goal,
        first_loss_hu=loss,
        blocked_waypoint=transition,
        predicted_los_s=graph.first_los_s if graph else None,
        predicted_ready_s=graph.critical_path_s
        if graph and graph.status == "ok"
        else None,
        engine_attempts=record.get("attempts", 0),
        engine_successes=record.get("successes", 0),
        engine_visible=record.get("visible", 0),
        observed_threshold_s=record.get("threshold"),
        repeatable=record.get("repeatable"),
        observed_los_s=record.get("los"),
        observed_shot_s=record.get("shot"),
        observed_point=record.get("pos"),
        trial_id=record.get("id"),
        point_error_hu=round(math.dist(goal, record["pos"]), 3)
        if goal and record.get("pos")
        else None,
    )

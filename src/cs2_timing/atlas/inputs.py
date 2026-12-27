"""Calculator input semantics. Experimental imports keep their own, permissive parsing."""

from __future__ import annotations

import math

import numpy as np

from cs2_timing.geometry.callouts import list_map_callouts
from cs2_timing.physics.weapons import calculator_weapon, get_weapon_spec

from .auto_calibrate import ACTIVE_DUTY_MAPS
from .schema import AtlasQuery


class OutOfScope(ValueError):
    """A valid request that the installed maps or ground model cannot represent."""


def normalize(query: AtlasQuery) -> AtlasQuery:
    # Revalidate changes applied with Pydantic's non-validating model_copy.
    q = AtlasQuery.model_validate(query)
    q.map_name = q.map_name.strip().lower()
    if q.map_name not in ACTIVE_DUTY_MAPS:
        raise OutOfScope(f"Unsupported map. Available: {', '.join(ACTIVE_DUTY_MAPS)}")
    q.weapon = calculator_weapon(q.weapon)
    spec = get_weapon_spec(q.weapon)
    if q.posture == "scoped" and spec.scope_time <= 0:
        raise ValueError(f"{q.weapon} does not have a scoped posture")
    if spec.slot == "utility" and q.action != "flash_support":
        raise OutOfScope("Choose a firearm or knife for a movement query")
    if q.vel[2] != 0 or math.hypot(*q.vel[:2]) > get_weapon_spec("knife").max_speed:
        raise OutOfScope("Ground starts only: vz=0 and horizontal speed at most 250 hu/s")
    q.yaw = math.remainder(q.yaw, 360)
    if q.posture == "walk" and q.action == "rifle_move":
        q.action = "shift_walk_move"
    if q.is_reloading or q.reload_remaining_s:
        if spec.slot in ("melee", "utility"):
            raise ValueError(f"{q.weapon} cannot reload")
        q.is_reloading = True
        if not q.reload_remaining_s:
            q.reload_remaining_s = spec.reload_time
    return q


def coordinates(loc):
    if isinstance(loc, str):
        if "," not in loc:
            return None
        loc = loc.split(",")
    xyz = tuple(map(float, loc))
    if len(xyz) != 3 or not all(math.isfinite(v) for v in xyz):
        raise ValueError("Expected three finite coordinates x,y,z")
    return xyz


def check_position(ctx, point):
    """Require a nearby NavMesh footprint on a compatible floor, even in snap mode.

    This is a domain check, not a claim that a player hull fits at this position.
    """
    from .geometry_error_audit import _dist_to_poly_2d

    x, y, z = point
    if any(abs(v) > 1e6 for v in point):
        raise OutOfScope("Position outside the supported map bounds")
    delta = ctx.centroids - point
    for i in np.argsort(np.sum(delta * delta, axis=1))[:32]:
        poly = ctx.nav.area(int(ctx.area_ids[i]))["corners"]
        if not poly or not min(c[2] for c in poly) - 36 <= z <= max(c[2] for c in poly) + 36:
            continue
        if _dist_to_poly_2d(x, y, [(p[0], p[1]) for p in poly]) <= 24:
            return
    raise OutOfScope("Position outside supported NavMesh. Use foot coordinates near a walkable floor.")


def exact_archive_endpoints(q, start, target):
    """Older books use rounded fingerprints and were collected at callout representatives."""
    for request, point, is_start in ((q.start, start, True), (q.end, target, False)):
        raw = coordinates(request)
        if raw is None:
            continue
        if raw != point:
            return False
        # Plain keys round to 4 decimals. Avoid borrowing another origin's evidence.
        reps = list_map_callouts(q.map_name, include_one_way_starts=is_start)
        if not any(r["pos"] == raw for r in reps):
            return False
    return True

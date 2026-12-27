"""Walkable pathfinding, string-pulling smoothing, terrain/ladder/jump/drop classification & reachability."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Sequence

from cs2_timing.geometry.map_loader import MapContext
from cs2_timing.types import Vec3

TerrainSegmentKind = Literal["flat", "ramp_climb", "jump_up", "ladder_climb", "drop_down", "crouch_tunnel"]


@dataclass(frozen=True)
class PathSegment:
    """One physically classified 3D segment along a CS2 navigation path."""

    start: Vec3
    end: Vec3
    kind: TerrainSegmentKind
    dist_3d_hu: float
    dist_xy_hu: float
    dz_hu: float
    turn_entry_deg: float = 0.0
    supported_grade: bool = False


@dataclass
class ClassifiedPath:
    """Full terrain-annotated path produced from real CS2 NavMesh + BVH ceiling checks."""

    waypoints: list[Vec3]
    segments: list[PathSegment] = field(default_factory=list)
    total_dist_hu: float = 0.0
    reachable: bool = True
    fallback_straight_line: bool = False
    num_ladders: int = 0
    num_jumps: int = 0
    num_drops: int = 0
    num_crouch_segments: int = 0
    ladder_climb_hu: float = 0.0
    crouch_dist_hu: float = 0.0
    drop_height_hu: float = 0.0
    elevation_gain_hu: float = 0.0
    elevation_drop_hu: float = 0.0


def find_nearest_walkable_point(
    ctx: MapContext,
    pos: Vec3,
    require_main_scc: bool = True,
    allow_one_way_start: bool = False,
) -> Vec3:
    idx = ctx.nearest_area_index(pos, require_main_scc=require_main_scc, allow_one_way_start=allow_one_way_start)
    if idx is None:
        return pos
    c = ctx.centroids[idx]
    return (float(c[0]), float(c[1]), float(c[2]))


def _smooth_waypoints(ctx: MapContext, raw_pts: list[Vec3], max_skip: int = 8) -> list[Vec3]:
    """Greedy line-of-sight string-pulling to remove artificial nav-centroid zig-zagging.

    Preserves ladders, jumps, drops, and low crouch ceilings so terrain transitions are never erased.
    """
    if len(raw_pts) <= 2:
        return raw_pts

    smoothed: list[Vec3] = [raw_pts[0]]
    i = 0
    n = len(raw_pts)
    while i < n - 1:
        best_j = i + 1
        upper = min(n - 1, i + max_skip)
        p_i = raw_pts[i]
        idx_i = ctx.nearest_area_index(p_i)
        is_special_i = idx_i is not None and (
            (len(ctx.area_has_ladder) > idx_i and bool(ctx.area_has_ladder[idx_i]))
            or (len(ctx.area_crouch_ceiling) > idx_i and bool(ctx.area_crouch_ceiling[idx_i]))
        )
        if not is_special_i:
            for j in range(upper, i + 1, -1):
                p_j = raw_pts[j]
                dz = abs(p_j[2] - p_i[2])
                dxy = math.hypot(p_j[0] - p_i[0], p_j[1] - p_i[1])
                if dz > 24.0 or dxy > 420.0:
                    continue
                # Never skip over intermediate ladder/crouch/elevation transitions
                if any(
                    abs(raw_pts[k][2] - p_i[2]) > 24.0
                    or (
                        (idx_k := ctx.nearest_area_index(raw_pts[k])) is not None
                        and (
                            (len(ctx.area_has_ladder) > idx_k and bool(ctx.area_has_ladder[idx_k]))
                            or (len(ctx.area_crouch_ceiling) > idx_k and bool(ctx.area_crouch_ceiling[idx_k]))
                        )
                    )
                    for k in range(i + 1, j)
                ):
                    continue
                waist_clear = ctx.vis.is_visible(
                    (p_i[0], p_i[1], p_i[2] + 36.0),
                    (p_j[0], p_j[1], p_j[2] + 36.0),
                )
                if not waist_clear:
                    continue
                knee_clear = ctx.vis.is_visible(
                    (p_i[0], p_i[1], p_i[2] + 18.0),
                    (p_j[0], p_j[1], p_j[2] + 18.0),
                )
                if knee_clear:
                    best_j = j
                    break
        smoothed.append(raw_pts[best_j])
        i = best_j
    return smoothed


def compute_path_waypoints_with_status(
    ctx: MapContext,
    start: Vec3,
    end: Vec3,
    smooth: bool = True,
) -> tuple[list[Vec3], float, bool]:
    """Find a walkable 3D path from start to end, also returning `used_fallback` flag."""
    if math.dist(start, end) < 24.0:
        return [start, end], math.dist(start, end), False

    start_snap = start
    end_snap = end
    area_path: list[int] | None = None
    try:
        area_path = ctx.nav.find_path(start_snap, end_snap)
    except Exception:
        area_path = None

    if not area_path:
        # Snap start allowing one-way drop-down starts (e.g. Nuke Silo, Mirage Shop), end on Main-SCC
        start_snap = find_nearest_walkable_point(ctx, start, require_main_scc=True, allow_one_way_start=True)
        end_snap = find_nearest_walkable_point(ctx, end, require_main_scc=True, allow_one_way_start=False)
        try:
            area_path = ctx.nav.find_path(start_snap, end_snap)
        except Exception:
            area_path = None

    if not area_path:
        # Fallback: snap both start and end to Main-SCC
        start_snap = find_nearest_walkable_point(ctx, start, require_main_scc=True, allow_one_way_start=False)
        end_snap = find_nearest_walkable_point(ctx, end, require_main_scc=True, allow_one_way_start=False)
        try:
            area_path = ctx.nav.find_path(start_snap, end_snap)
        except Exception:
            area_path = None

    if not area_path:
        return [start, end], math.dist(start, end) * 1.25, True

    pts: list[Vec3] = [start_snap]
    for aid in area_path[1:-1]:
        c = ctx.area_centroid(aid)
        if c is not None and math.dist(pts[-1], c) > 8.0:
            pts.append(c)
    if math.dist(pts[-1], end_snap) > 4.0:
        pts.append(end_snap)

    if smooth and len(pts) > 2:
        pts = _smooth_waypoints(ctx, pts)

    total_dist = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
    return pts, float(total_dist), False


def compute_path_waypoints(
    ctx: MapContext,
    start: Vec3,
    end: Vec3,
    smooth: bool = True,
) -> tuple[list[Vec3], float]:
    """Find a walkable 3D waypoint path from start to end on the real CS2 NavMesh."""
    pts, dist, _ = compute_path_waypoints_with_status(ctx, start, end, smooth=smooth)
    return pts, dist


def _continuous_grade(
    p0: Vec3, p1: Vec3, c0: Sequence[Vec3], c1: Sequence[Vec3]
) -> bool:
    """Require a supported grade, not just a negative waypoint delta.

    Accept a single sloping polygon or two sharing an edge. Check the feet
    against the local surface so a nearby stair cannot mask a real drop.
    """
    if not c0 or not c1:
        return False
    if c0 != c1 and sum(any(math.dist(a, b) < 0.1 for b in c1) for a in c0) < 2:
        return False
    for point, corners in ((p0, c0), (p1, c1)):
        if max(v[2] for v in corners) - min(v[2] for v in corners) < 14:
            return False
        # Interpolate the supporting nav triangle at the actual XY.
        x, y, z = point
        ax, ay, az = corners[0]
        for b, c in zip(corners[1:], corners[2:]):
            bx, by = b[0] - ax, b[1] - ay
            cx, cy = c[0] - ax, c[1] - ay
            det = bx * cy - by * cx
            if abs(det) < 1e-6:
                continue
            u = ((x - ax) * cy - (y - ay) * cx) / det
            v = (bx * (y - ay) - by * (x - ax)) / det
            if (
                min(u, v, 1 - u - v) >= -1e-5
                and abs(z - az - u * (b[2] - az) - v * (c[2] - az)) <= 12
            ):
                break
        else:
            return False
    return True


def analyze_path_terrain(
    ctx: MapContext,
    waypoints: Sequence[Vec3],
    *,
    used_fallback: bool = False,
) -> ClassifiedPath:
    """Classify every segment along a 3D waypoint path into CS2 terrain mechanics.

    Detects:
      - `ladder_climb`  : NavMesh ladder anchors OR steep vertical climb (dz >= 66 hu, dxy < 150 hu)
      - `jump_up`       : Steep upward step (dz >= 20 hu & slope > 0.65, or dz >= 42 hu)
      - `drop_down`     : Descent >=45 hu without a confirmed continuous slope
      - `crouch_tunnel` : BVH overhead ceiling < 70 hu above floor (forced crouch 0.34x speed)
      - `ramp_climb`    : Gradual stair/ramp climb (14 <= dz < 42 hu, slope <= 0.65)
      - `flat`          : Standard level ground traversal
    """
    wps = list(waypoints)
    if len(wps) < 2:
        return ClassifiedPath(waypoints=wps, reachable=not used_fallback, fallback_straight_line=used_fallback)

    segs: list[PathSegment] = []
    n_lad = n_jmp = n_drp = n_cr = 0
    lad_hu = cr_hu = drp_hu = eg_hu = ed_hu = 0.0
    prev_dir: tuple[float, float] | None = None

    for i in range(len(wps) - 1):
        p0, p1 = wps[i], wps[i + 1]
        d3 = math.dist(p0, p1)
        if d3 < 1e-3:
            continue
        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        dxy = math.hypot(dx, dy)
        if dz > 0:
            eg_hu += dz
        else:
            ed_hu += -dz

        turn_deg = 0.0
        if dxy >= 4.0:
            cur_dir = (dx / dxy, dy / dxy)
            if prev_dir is not None:
                cos_a = max(-1.0, min(1.0, prev_dir[0] * cur_dir[0] + prev_dir[1] * cur_dir[1]))
                turn_deg = math.degrees(math.acos(cos_a))
            prev_dir = cur_dir

        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5, (p0[2] + p1[2]) * 0.5)
        idx0 = ctx.nearest_area_index(p0)
        idx1 = ctx.nearest_area_index(p1)
        idx_m = ctx.nearest_area_index(mid)

        aid0 = int(ctx.area_ids[idx0]) if idx0 is not None else -1
        aid1 = int(ctx.area_ids[idx1]) if idx1 is not None else -1
        is_lad_pair = (aid0, aid1) in ctx.ladder_connected_pairs
        has_lad_flag = (
            (idx0 is not None and len(ctx.area_has_ladder) > idx0 and bool(ctx.area_has_ladder[idx0]))
            or (idx1 is not None and len(ctx.area_has_ladder) > idx1 and bool(ctx.area_has_ladder[idx1]))
        )
        is_crouch_mid = idx_m is not None and len(ctx.area_crouch_ceiling) > idx_m and bool(ctx.area_crouch_ceiling[idx_m])
        # Double-check midpoint directly with BVH ceiling raycast
        if not is_crouch_mid and abs(dz) < 20.0:
            stand_ok = ctx.vis.is_visible((mid[0], mid[1], mid[2] + 24.0), (mid[0], mid[1], mid[2] + 70.0))
            crouch_ok = ctx.vis.is_visible((mid[0], mid[1], mid[2] + 24.0), (mid[0], mid[1], mid[2] + 48.0))
            if (not stand_ok) and crouch_ok:
                is_crouch_mid = True

        slope = dz / max(dxy, 1.0)
        # Compute true vertical lip gap between area corners to distinguish walkable CS2 stairs
        # (sv_stepsize = 18 hu, sloped polygons) from real vertical ledge/crate jumps (lip_gap > 18 hu).
        lip_gap = dz
        c0, c1 = [], []
        if aid0 >= 0 and aid1 >= 0:
            try:
                c0 = ctx.nav.area(aid0).get("corners", [])
                c1 = ctx.nav.area(aid1).get("corners", [])
                if c0 and c1:
                    lip_gap = min(float(c[2]) for c in c1) - max(float(c[2]) for c in c0)
            except Exception:
                lip_gap = dz

        supported_grade = abs(slope) <= 0.81 and abs(dz) >= 1.0 and _continuous_grade(p0, p1, c0, c1)
        kind: TerrainSegmentKind
        # Max CS2 crouch-jump height is ~65 hu; only classify ladder_climb when NavMesh ladder metadata
        # is present OR vertical step >= 95 hu (impossible without a ladder).
        if (is_lad_pair and abs(dz) >= 40.0) or (has_lad_flag and dz >= 48.0 and dxy < 160.0) or (dz >= 95.0 and dxy < 120.0):
            kind = "ladder_climb"
            n_lad += 1
            lad_hu += max(abs(dz), d3)
        elif dz <= -45.0 and supported_grade:
            kind = "flat"  # existing ground category also covers walkable descents
        elif dz <= -45.0:
            kind = "drop_down"
            n_drp += 1
            drp_hu += abs(dz)
        elif lip_gap > 18.0 and ((dz >= 42.0 and slope > 0.70) or (dz >= 24.0 and slope > 0.95)):
            kind = "jump_up"
            n_jmp += 1
        elif is_crouch_mid:
            kind = "crouch_tunnel"
            n_cr += 1
            cr_hu += d3
        elif dz >= 14.0:
            kind = "ramp_climb"
        else:
            kind = "flat"

        segs.append(
            PathSegment(
                start=p0,
                end=p1,
                kind=kind,
                dist_3d_hu=round(d3, 2),
                dist_xy_hu=round(dxy, 2),
                dz_hu=round(dz, 2),
                turn_entry_deg=round(turn_deg, 1),
                supported_grade=supported_grade,
            )
        )

    return ClassifiedPath(
        waypoints=wps,
        segments=segs,
        total_dist_hu=round(sum(s.dist_3d_hu for s in segs), 2),
        reachable=not used_fallback,
        fallback_straight_line=used_fallback,
        num_ladders=n_lad,
        num_jumps=n_jmp,
        num_drops=n_drp,
        num_crouch_segments=n_cr,
        ladder_climb_hu=round(lad_hu, 1),
        crouch_dist_hu=round(cr_hu, 1),
        drop_height_hu=round(drp_hu, 1),
        elevation_gain_hu=round(eg_hu, 1),
        elevation_drop_hu=round(ed_hu, 1),
    )

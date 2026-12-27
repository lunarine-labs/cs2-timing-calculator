"""3D BVH raycast visibility, orientation/FOV-aware sightlines, first-LOS finder & opportunity cost."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

from cs2_timing.geometry.map_loader import MapContext
from cs2_timing.physics.kinematics import (
    DEFAULT_PHYSICS,
    bearing_yaw_deg,
    shortest_angle_delta_deg,
)
from cs2_timing.types import Vec3

from .engine_visibility import trace_many

EYE_STAND = 64.0
EYE_CROUCH = 46.0
CHEST_STAND = 46.0
CHEST_CROUCH = 32.0
SHOULDER_OFFSET_HU = 12.0


@dataclass(frozen=True)
class SmokeVolume:
    """Dynamic active CS2 volumetric smoke cloud (approximate radius ~144 hu)."""

    center: Vec3
    radius_hu: float = 144.0


def _segment_intersects_sphere(p0: Vec3, p1: Vec3, center: Vec3, radius: float) -> bool:
    """Exact 3D line-segment vs sphere intersection test for dynamic smoke occlusion."""
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    seg_len2 = dx * dx + dy * dy + dz * dz
    if seg_len2 < 1e-6:
        return math.dist(p0, center) <= radius
    t = ((center[0] - p0[0]) * dx + (center[1] - p0[1]) * dy + (center[2] - p0[2]) * dz) / seg_len2
    t = max(0.0, min(1.0, t))
    closest = (p0[0] + t * dx, p0[1] + t * dy, p0[2] + t * dz)
    return math.dist(closest, center) <= radius


@dataclass(frozen=True)
class OrientedLOSResult:
    """Position, posture, dynamic-smoke, and orientation-aware 3D Line-of-Sight check result."""

    has_geometric_los: bool
    smoke_occluded: bool
    in_fov: bool
    on_crosshair: bool
    exposure_type: Literal["full_body", "head_only_headglitch", "shoulder_peek", "smoke_blocked", "occluded"]
    head_visible: bool
    chest_visible: bool
    shoulder_visible: bool
    distance_3d_hu: float
    yaw_to_target_deg: float
    pitch_to_target_deg: float
    yaw_delta_deg: float
    pitch_delta_deg: float
    turn_time_to_aim_s: float


def has_player_los(
    ctx: MapContext,
    observer_pos: Vec3,
    target_pos: Vec3,
    observer_crouching: bool = False,
    target_crouching: bool = False,
) -> bool:
    """Check if observer's eye position has clear 3D raycast LOS to target's head or chest."""
    obs_z = observer_pos[2] + (EYE_CROUCH if observer_crouching else EYE_STAND)
    obs_eye = (observer_pos[0], observer_pos[1], obs_z)
    tgt_head = (target_pos[0], target_pos[1], target_pos[2] + (EYE_CROUCH if target_crouching else EYE_STAND))
    tgt_chest = (target_pos[0], target_pos[1], target_pos[2] + (CHEST_CROUCH if target_crouching else CHEST_STAND))
    res = trace_many(ctx, [obs_eye, obs_eye], [tgt_head, tgt_chest])
    return bool(res[0] or res[1])


def check_oriented_3d_los(
    ctx: MapContext,
    observer_pos: Vec3,
    observer_yaw: float,
    observer_pitch: float,
    target_pos: Vec3,
    *,
    observer_crouching: bool = False,
    target_crouching: bool = False,
    hfov_deg: float = 106.0,
    vfov_deg: float = 74.0,
    crosshair_tol_deg: float = 5.0,
    active_smokes: Sequence[SmokeVolume] = (),
) -> OrientedLOSResult:
    """Full 3D sightline test accounting for position, standing/crouching height, facing (yaw/pitch), FOV & dynamic smokes."""
    obs_eye = (observer_pos[0], observer_pos[1], observer_pos[2] + (EYE_CROUCH if observer_crouching else EYE_STAND))
    tgt_head_z = target_pos[2] + (EYE_CROUCH if target_crouching else EYE_STAND)
    tgt_chest_z = target_pos[2] + (CHEST_CROUCH if target_crouching else CHEST_STAND)

    dx = target_pos[0] - obs_eye[0]
    dy = target_pos[1] - obs_eye[1]
    dz = tgt_head_z - obs_eye[2]
    dxy = max(1e-3, math.hypot(dx, dy))
    dist_3d = math.sqrt(dx * dx + dy * dy + dz * dz)

    # Perpendicular unit vector in XY for left/right shoulder ray targets
    px, py = -dy / dxy, dx / dxy
    tgt_head = (target_pos[0], target_pos[1], tgt_head_z)
    tgt_chest = (target_pos[0], target_pos[1], tgt_chest_z)
    tgt_lsh = (target_pos[0] + px * SHOULDER_OFFSET_HU, target_pos[1] + py * SHOULDER_OFFSET_HU, tgt_chest_z)
    tgt_rsh = (target_pos[0] - px * SHOULDER_OFFSET_HU, target_pos[1] - py * SHOULDER_OFFSET_HU, tgt_chest_z)

    ray_ends = [tgt_head, tgt_chest, tgt_lsh, tgt_rsh]
    flags = trace_many(ctx, [obs_eye] * 4, ray_ends)
    head_v, chest_v, lsh_v, rsh_v = bool(flags[0]), bool(flags[1]), bool(flags[2]), bool(flags[3])
    sh_v = lsh_v or rsh_v
    raw_geom_los = head_v or chest_v or sh_v

    # Check dynamic volumetric smoke occlusion against any geometrically visible rays
    smoke_occluded = False
    if raw_geom_los and active_smokes:
        head_s = head_v and not any(_segment_intersects_sphere(obs_eye, tgt_head, s.center, s.radius_hu) for s in active_smokes)
        chest_s = chest_v and not any(_segment_intersects_sphere(obs_eye, tgt_chest, s.center, s.radius_hu) for s in active_smokes)
        lsh_s = lsh_v and not any(_segment_intersects_sphere(obs_eye, tgt_lsh, s.center, s.radius_hu) for s in active_smokes)
        rsh_s = rsh_v and not any(_segment_intersects_sphere(obs_eye, tgt_rsh, s.center, s.radius_hu) for s in active_smokes)
        if not (head_s or chest_s or lsh_s or rsh_s):
            smoke_occluded = True
        head_v, chest_v, sh_v = head_s, chest_s, (lsh_s or rsh_s)

    geom_los = head_v or chest_v or sh_v
    if smoke_occluded:
        exp: Literal["full_body", "head_only_headglitch", "shoulder_peek", "smoke_blocked", "occluded"] = "smoke_blocked"
    elif head_v and chest_v:
        exp = "full_body"
    elif head_v:
        exp = "head_only_headglitch"
    elif chest_v or sh_v:
        exp = "shoulder_peek"
    else:
        exp = "occluded"

    yaw_to = bearing_yaw_deg(observer_pos, target_pos)
    pitch_to = -math.degrees(math.atan2(dz, dxy))
    yaw_delta = shortest_angle_delta_deg(observer_yaw, yaw_to)
    pitch_delta = abs(pitch_to - observer_pitch)
    ang_total = math.hypot(yaw_delta, pitch_delta)

    in_fov = geom_los and (yaw_delta <= hfov_deg * 0.5) and (pitch_delta <= vfov_deg * 0.5)
    on_xhair = geom_los and (ang_total <= crosshair_tol_deg)
    turn_s = 0.0 if ang_total < 4.0 else DEFAULT_PHYSICS.human_turn_latency_s + ang_total / DEFAULT_PHYSICS.human_turn_rate_deg_s

    return OrientedLOSResult(
        has_geometric_los=geom_los,
        smoke_occluded=smoke_occluded,
        in_fov=in_fov,
        on_crosshair=on_xhair,
        exposure_type=exp,
        head_visible=head_v,
        chest_visible=chest_v,
        shoulder_visible=sh_v,
        distance_3d_hu=round(dist_3d, 1),
        yaw_to_target_deg=round(yaw_to, 2),
        pitch_to_target_deg=round(pitch_to, 2),
        yaw_delta_deg=round(yaw_delta, 2),
        pitch_delta_deg=round(pitch_delta, 2),
        turn_time_to_aim_s=round(turn_s, 4),
    )


def _sample_polyline(waypoints: Sequence[Vec3], step_hu: float = 28.0) -> list[tuple[Vec3, int]]:
    """Densify a 3D polyline at fixed spatial intervals, tracking original segment indices."""
    if not waypoints:
        return []
    if len(waypoints) == 1:
        return [(waypoints[0], 0)]
    samples: list[tuple[Vec3, int]] = [(waypoints[0], 0)]
    for seg_idx in range(len(waypoints) - 1):
        p0 = waypoints[seg_idx]
        p1 = waypoints[seg_idx + 1]
        seg_len = math.dist(p0, p1)
        if seg_len < 1e-3:
            continue
        n_steps = max(1, int(math.ceil(seg_len / step_hu)))
        for s in range(1, n_steps + 1):
            t = s / n_steps
            pt = (
                p0[0] + t * (p1[0] - p0[0]),
                p0[1] + t * (p1[1] - p0[1]),
                p0[2] + t * (p1[2] - p0[2]),
            )
            samples.append((pt, seg_idx))
    return samples


def find_first_los_along_path(
    ctx: MapContext,
    waypoints: Sequence[Vec3],
    target_pos: Vec3,
    smoke_blocking_direct: bool = False,
    step_hu: float = 4.0,
    observer_crouching: bool = False,
    target_crouching: bool = False,
    stand_after_start: bool = False,
) -> tuple[list[Vec3], bool]:
    """Return the first visible sample, or an empty path if no sample is visible."""
    if not waypoints:
        return [], False

    obs_eye_h = EYE_CROUCH if observer_crouching else EYE_STAND
    tgt_head_h = EYE_CROUCH if target_crouching else EYE_STAND
    tgt_chest_h = CHEST_CROUCH if target_crouching else CHEST_STAND

    if step_hu <= 0 or not math.isfinite(step_hu):
        raise ValueError("LOS spacing must be positive and finite")
    samples = _sample_polyline(waypoints, step_hu=step_hu)
    tgt_head = (target_pos[0], target_pos[1], target_pos[2] + tgt_head_h)
    tgt_chest = (target_pos[0], target_pos[1], target_pos[2] + tgt_chest_h)

    starts: list[Vec3] = []
    ends: list[Vec3] = []
    for i, (pt, _) in enumerate(samples):
        height = EYE_STAND if stand_after_start and i else obs_eye_h
        eye = (pt[0], pt[1], pt[2] + height)
        starts.append(eye)
        ends.append(tgt_head)
        starts.append(eye)
        ends.append(tgt_chest)

    vis_flags = trace_many(ctx, starts, ends, paired=True)

    walked = 0.0
    for idx, (pt, seg_idx) in enumerate(samples):
        if idx:
            walked += math.dist(samples[idx-1][0], pt)
        visible = bool(vis_flags[2 * idx] or vis_flags[2 * idx + 1])
        if visible:
            if smoke_blocking_direct and walked < 168.0:
                continue
            if idx == 0:
                return [waypoints[0]], True
            prefix = list(waypoints[: seg_idx + 1])
            if prefix[-1] != pt:
                prefix.append(pt)
            return prefix, False

    return [], False


def compute_sightline_opportunity_cost(
    ctx: MapContext,
    start_pos: Vec3,
    end_pos: Vec3,
) -> tuple[float, list[str]]:
    """Measure what fraction of currently held sightlines (and which callouts) are lost by moving."""
    if math.dist(start_pos, end_pos) < 32.0:
        return 0.0, []

    anchors = ctx.strategic_indices
    start_eye = (start_pos[0], start_pos[1], start_pos[2] + EYE_STAND)
    end_eye = (end_pos[0], end_pos[1], end_pos[2] + EYE_STAND)

    anchor_eyes = [
        (float(ctx.centroids[idx, 0]), float(ctx.centroids[idx, 1]), float(ctx.centroids[idx, 2]) + EYE_STAND)
        for idx in anchors
    ]

    vis_start = ctx.vis.is_visible_many([start_eye] * len(anchor_eyes), anchor_eyes)
    vis_end = ctx.vis.is_visible_many([end_eye] * len(anchor_eyes), anchor_eyes)

    held_count = 0
    lost_count = 0
    lost_callouts_set: set[str] = set()
    for local_i, anchor_idx in enumerate(anchors):
        if vis_start[local_i]:
            held_count += 1
            if not vis_end[local_i]:
                lost_count += 1
                cname = ctx.area_callouts[int(anchor_idx)]
                if cname and cname != "OpenArea":
                    lost_callouts_set.add(cname)

    if held_count == 0:
        return 0.0, []
    return float(lost_count / held_count), sorted(lost_callouts_set)[:6]

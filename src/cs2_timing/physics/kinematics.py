"""64-tick ground kinematics, counter-strafing, and tactical timing estimates.

Implements Valve's PM_Friction and PM_Accelerate tick equations:
  - Friction drop per tick: control = max(speed, sv_stopspeed); drop = control * sv_friction * dt
  - Acceleration per tick: addspeed = wishspeed - currentspeed; accelspeed = min(addspeed, sv_accelerate * dt * wishspeed)
  - Accurate firing threshold: speed <= 0.34 * weapon_max_speed
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Sequence

import numpy as np

from cs2_timing.config import load_yaml_config
from cs2_timing.physics.weapons import WeaponSpec, get_weapon_spec
from cs2_timing.types import KinematicBreakdown, PlayerSnapshot, TacticalAction, Vec3


@dataclass(frozen=True)
class PhysicsConstants:
    tick_rate: float = 64.0
    dt: float = 1.0 / 64.0
    sv_accelerate: float = 5.5
    sv_friction: float = 5.2
    sv_stopspeed: float = 80.0
    walk_speed_ratio: float = 0.52
    crouch_speed_ratio: float = 0.34
    accurate_speed_ratio: float = 0.34
    eye_height_standing: float = 64.0
    eye_height_crouching: float = 46.0
    human_turn_rate_deg_s: float = 420.0
    human_turn_latency_s: float = 0.065

    @classmethod
    def from_config(cls) -> "PhysicsConstants":
        raw = load_yaml_config("weapons.yaml")["physics"]
        return cls(
            tick_rate=float(raw["tick_rate"]),
            dt=float(raw["dt"]),
            sv_accelerate=float(raw["sv_accelerate"]),
            sv_friction=float(raw["sv_friction"]),
            sv_stopspeed=float(raw["sv_stopspeed"]),
            walk_speed_ratio=float(raw["walk_speed_ratio"]),
            crouch_speed_ratio=float(raw["crouch_speed_ratio"]),
            accurate_speed_ratio=float(raw["accurate_speed_ratio"]),
            eye_height_standing=float(raw["eye_height_standing"]),
            eye_height_crouching=float(raw["eye_height_crouching"]),
            human_turn_rate_deg_s=float(raw["human_turn_rate_deg_s"]),
            human_turn_latency_s=float(raw["human_turn_latency_s"]),
        )


DEFAULT_PHYSICS = PhysicsConstants()


def _pm_friction_2d(vx: float, vy: float, phys: PhysicsConstants = DEFAULT_PHYSICS) -> tuple[float, float]:
    speed = math.hypot(vx, vy)
    if speed < 1e-4:
        return 0.0, 0.0
    control = max(speed, phys.sv_stopspeed)
    drop = control * phys.sv_friction * phys.dt
    new_speed = max(0.0, speed - drop)
    scale = new_speed / speed
    return vx * scale, vy * scale


def _pm_accelerate_2d(
    vx: float,
    vy: float,
    wish_dx: float,
    wish_dy: float,
    wish_speed: float,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> tuple[float, float]:
    if wish_speed <= 0.0:
        return vx, vy
    current_speed = vx * wish_dx + vy * wish_dy
    add_speed = wish_speed - current_speed
    if add_speed <= 0.0:
        return vx, vy
    accel_speed = min(phys.sv_accelerate * phys.dt * wish_speed, add_speed)
    return vx + accel_speed * wish_dx, vy + accel_speed * wish_dy


def ground_velocity_tick(
    vx: float, vy: float, heading_deg: float | None, wish_speed: float,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> tuple[float, float]:
    """One unobstructed ground tick. Heading is effective world input, None means release.

    For an unchanged weapon and posture, cap the resultant speed after a
    direction change. Do not snap pre-existing excess momentum to the cap.
    Excludes landing penalties, collisions, ladder movement and air control.
    """
    if wish_speed <= 0:
        raise ValueError("Positive movement speed required")
    limit = max(math.hypot(vx, vy), wish_speed)
    vx, vy = _pm_friction_2d(vx, vy, phys)
    if heading_deg is None:
        return vx, vy
    yaw = math.radians(heading_deg)
    vx, vy = _pm_accelerate_2d(vx, vy, math.cos(yaw), math.sin(yaw), wish_speed, phys)
    scale = max(1.0, math.hypot(vx, vy) / limit)
    return vx / scale, vy / scale


@lru_cache(maxsize=8192)
def ground_turn_loss(
    degrees: float, distance: float, limit: float, phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> float:
    """Extra seconds for a full-speed direction change on an open floor.

    Integrate the arc-length deficit until recovery or the next waypoint.
    Beyond the tested range use only the first 90 degrees. This excludes
    steering corrections, obstacles and human reaction time.
    """
    if distance <= 0 or degrees <= 0:
        return 0.0
    vx, vy = limit, 0.0
    travel = deficit = 0.0
    for _ in range(int(phys.tick_rate)):
        old = math.hypot(vx, vy)
        vx, vy = ground_velocity_tick(vx, vy, min(90.0, degrees), limit, phys)
        new = math.hypot(vx, vy)
        mean = (old + new) / 2
        dt = min(phys.dt, (distance - travel) / max(mean, 1e-9))
        deficit += dt * (1 - mean / limit)
        travel += dt * mean
        if travel >= distance or new >= limit - 1e-4:
            break
    return max(0.0, deficit)


def natural_decel_stop_time(
    initial_speed: float,
    weapon_max_speed: float,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> float:
    """Time (seconds) to drop below 34% accurate threshold by releasing movement keys only."""
    threshold = phys.accurate_speed_ratio * weapon_max_speed
    v = abs(initial_speed)
    if v <= threshold:
        return 0.0
    ticks = 0
    while v > threshold and ticks < 128:
        v, _ = _pm_friction_2d(v, 0.0, phys)
        ticks += 1
    return ticks * phys.dt


def counter_strafe_stop_time(
    initial_speed: float,
    weapon_max_speed: float,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> float:
    """Time (seconds) to drop below 34% accurate threshold using opposing-key counter-strafe."""
    threshold = phys.accurate_speed_ratio * weapon_max_speed
    vx = abs(initial_speed)
    if vx <= threshold:
        return 0.0
    ticks = 0
    while abs(vx) > threshold and ticks < 128:
        vx, _ = _pm_friction_2d(vx, 0.0, phys)
        vx, _ = _pm_accelerate_2d(vx, 0.0, -1.0, 0.0, weapon_max_speed, phys)
        ticks += 1
        if vx <= 0.0:
            break
    return ticks * phys.dt


def simulate_1d_travel_time(
    distance_hu: float,
    initial_speed: float,
    wish_speed: float,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
) -> tuple[float, float]:
    """Integrate unobstructed horizontal travel from the first effective input.

    Returns:
        (elapsed_seconds, terminal_speed_hu_s)
    """
    if not all(math.isfinite(x) for x in (distance_hu, initial_speed, wish_speed)):
        raise ValueError("Travel inputs must be finite")
    if distance_hu <= 0:
        return 0.0, max(0.0, initial_speed)
    pos = 0.0
    # Initial speed is signed along the route. Reversing direction loses
    # distance first. Discarding the negative part gives a free instant stop.
    v = initial_speed
    ticks = 0
    if wish_speed <= 0 or phys.dt <= 0 or phys.sv_accelerate <= 0:
        raise ValueError("Positive speed, tick interval and acceleration required")
    while pos < distance_hu:
        previous = v
        v, _ = _pm_friction_2d(v, 0.0, phys)
        v, _ = _pm_accelerate_2d(v, 0.0, 1.0, 0.0, wish_speed, phys)
        if v == previous and v > 0:
            return ticks * phys.dt + (distance_hu - pos) / v, v
        # The dedicated server moves by the mean of pre/post velocities on
        # acceleration ticks. Using the end velocity alone gains half a tick.
        step_speed = (previous + v) * 0.5
        pos += step_speed * phys.dt
        ticks += 1
    # Subtick linear interpolation on final step for smooth continuous timing
    if pos > distance_hu and step_speed > 0:
        overshoot_s = (pos - distance_hu) / step_speed
        elapsed = max(0.0, ticks * phys.dt - overshoot_s)
    else:
        elapsed = ticks * phys.dt
    return elapsed, v


def knife_switch_breakeven_distance(weapon: str | WeaponSpec) -> float:
    """Minimum travel distance (hu) where switching to knife & back beats running with weapon out."""
    spec = get_weapon_spec(weapon) if isinstance(weapon, str) else weapon
    knife = get_weapon_spec("knife")
    if spec.max_speed >= knife.max_speed - 1.0:
        return float("inf")
    # Overhead: switching to knife (~0.05s input) + weapon deploy before shooting (partially hidden during run,
    # but you must switch back to weapon `deploy_time` seconds before LOS, running slower during deploy).
    # Effective net speed gain requires: d / v_w > (d - d_deploy) / v_k + d_deploy / v_w + 0.05
    # => (d - d_deploy) * (1/v_w - 1/v_k) > 0.05
    d_deploy = spec.deploy_time * spec.max_speed
    # Plus exposure risk buffer (~0.18s) if caught mid-switch
    extra_d = 0.18 / (1.0 / spec.max_speed - 1.0 / knife.max_speed)
    return d_deploy + extra_d


def shortest_angle_delta_deg(yaw_from: float, yaw_to: float) -> float:
    diff = (yaw_to - yaw_from + 180.0) % 360.0 - 180.0
    return abs(diff)


def bearing_yaw_deg(p_from: Vec3, p_to: Vec3) -> float:
    return math.degrees(math.atan2(p_to[1] - p_from[1], p_to[0] - p_from[0]))


def path_geometry_metrics(waypoints: Sequence[Vec3]) -> tuple[float, float, float, float]:
    """Compute (path_length_hu, total_turn_deg, elevation_gain_hu, elevation_drop_hu)."""
    if len(waypoints) < 2:
        return 0.0, 0.0, 0.0, 0.0
    pts = np.asarray(waypoints, dtype=np.float64)
    diffs = pts[1:] - pts[:-1]
    seg_lens = np.linalg.norm(diffs, axis=1)
    total_len = float(np.sum(seg_lens))

    dz = diffs[:, 2]
    elev_gain = float(np.sum(np.clip(dz, 0.0, None)))
    elev_drop = float(np.sum(np.clip(-dz, 0.0, None)))

    total_turn = 0.0
    xy_diffs = diffs[:, :2]
    xy_norms = np.linalg.norm(xy_diffs, axis=1)
    prev_dir: np.ndarray | None = None
    for i in range(len(xy_diffs)):
        if xy_norms[i] < 4.0:
            continue
        cur_dir = xy_diffs[i] / xy_norms[i]
        if prev_dir is not None:
            cos_a = float(np.clip(np.dot(prev_dir, cur_dir), -1.0, 1.0))
            total_turn += math.degrees(math.acos(cos_a))
        prev_dir = cur_dir

    return total_len, total_turn, elev_gain, elev_drop


def compute_kinematic_breakdown(
    actor: PlayerSnapshot,
    target_pos: Vec3,
    waypoints_to_los: Sequence[Vec3],
    full_path_distance_hu: float,
    already_has_los: bool,
    action: TacticalAction,
    sightlines_lost_ratio: float = 0.0,
    lost_callouts: list[str] | None = None,
    phys: PhysicsConstants = DEFAULT_PHYSICS,
    require_stop_and_aim: bool = True,
    *,
    classified_path=None,
    graph=None,
    route_via: str = "direct",
) -> KinematicBreakdown:
    """Compute exact deterministic Source-2 kinematic timing breakdown for a candidate action."""
    from cs2_timing.atlas.action_graph import build_action_graph

    g = graph or build_action_graph(
        actor, target_pos, waypoints_to_los, already_has_los, action,
        "counter_strafe" if require_stop_and_aim else "none", phys, classified_path,
    )
    dist, turn, gain, drop = path_geometry_metrics(waypoints_to_los)

    def duration(*prefixes: str) -> float:
        return round(sum(n.duration_s for n in g.nodes if n.node_id.startswith(prefixes)), 4)

    return KinematicBreakdown(
        action=action, status=g.status, route_via=route_via, first_los_s=g.first_los_s if graph is not None else None,
        path_distance_hu=full_path_distance_hu, direct_distance_hu=math.dist(actor.pos, target_pos),
        distance_to_first_los_hu=dist, first_los_point=waypoints_to_los[-1] if waypoints_to_los else actor.pos,
        num_waypoints=len(waypoints_to_los), total_turn_deg=turn, elevation_gain_hu=gain, elevation_drop_hu=drop,
        disengage_time_s=duration("disengage"), turn_time_s=duration("turn_"),
        move_time_s=duration("move_", "terrain_"),
        weapon_switch_overhead_s=duration("switch_", "deploy_", "weapon_ready", "equip_", "pull_pin"),
        counter_strafe_time_s=duration("decel_stop"), scope_or_aim_settle_s=duration("aim_settle", "flash_fuse"),
        analytical_total_time_s=g.critical_path_s, already_has_los=already_has_los,
        sightlines_lost_ratio=sightlines_lost_ratio, lost_callouts=lost_callouts or [],
    )

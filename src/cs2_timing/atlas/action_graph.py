"""Exact Sequential & Parallel Action-Graph (DAG) Critical-Path Scheduler for CS2.

Models CS2 tactical maneuvers as Directed Acyclic Graphs (DAGs) so parallel actions
(e.g., deploying primary weapon while running the final leg, pulling a flashbang while
moving to lineup, or turning while accelerating) overlap accurately in wall-clock time
instead of being double-counted by naive summation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

from cs2_timing.atlas.schema import ActionNode
from cs2_timing.geometry.navigation import ClassifiedPath
from cs2_timing.physics.kinematics import (
    DEFAULT_PHYSICS,
    PhysicsConstants,
    bearing_yaw_deg,
    counter_strafe_stop_time,
    ground_turn_loss,
    knife_switch_breakeven_distance,
    natural_decel_stop_time,
    path_geometry_metrics,
    shortest_angle_delta_deg,
    simulate_1d_travel_time,
)
from cs2_timing.physics.weapons import get_weapon_spec
from cs2_timing.types import PlayerSnapshot, TacticalAction, Vec3


@dataclass
class _RawNode:
    node_id: str
    label: str
    duration_s: float
    depends_on: list[str] = field(default_factory=list)
    source: str = "source2_model"
    scalable_by_empirical: bool = False  # True for movement/execution legs subject to human/map variance


@dataclass
class ScheduledActionGraph:
    nodes: list[ActionNode]
    critical_path_s: float
    sum_durations_s: float
    parallel_saved_s: float
    scalable_critical_s: float
    fixed_critical_s: float
    knife_breakeven_hu: float
    status: str = "ok"

    @property
    def first_los_s(self) -> float | None:
        if self.status != "ok":
            return None
        return max((node.end_s for node in self.nodes if node.node_id.startswith(("move_", "terrain_"))), default=0.0)


def schedule_dag(raw_nodes: list[_RawNode]) -> tuple[list[ActionNode], float, float, float]:
    """Exact topological critical-path scheduling (Early Start / Early Finish + Late Start / Float)."""
    if len({n.node_id for n in raw_nodes}) != len(raw_nodes):
        raise ValueError("Duplicate DAG node id")
    es: dict[str, float] = {}
    ef: dict[str, float] = {}

    # Topological forward pass (raw_nodes are appended in valid dependency order; guard with loop)
    ordered = []
    remaining = list(raw_nodes)
    while remaining:
        progressed = False
        nxt: list[_RawNode] = []
        for n in remaining:
            if all(dep in ef for dep in n.depends_on):
                start = max((ef[d] for d in n.depends_on), default=0.0)
                es[n.node_id] = start
                ef[n.node_id] = start + max(0.0, n.duration_s)
                ordered.append(n)
                progressed = True
            else:
                nxt.append(n)
        if not progressed:
            raise ValueError(f"Cycle or missing dependency in action DAG: {[n.node_id for n in nxt]}")
        remaining = nxt

    raw_nodes = ordered
    makespan = max(ef.values(), default=0.0)

    # Backward pass for exact critical-path identification (zero slack)
    succs: dict[str, list[str]] = {n.node_id: [] for n in raw_nodes}
    for n in raw_nodes:
        for d in n.depends_on:
            succs[d].append(n.node_id)

    lf: dict[str, float] = {}
    ls: dict[str, float] = {}
    for n in reversed(raw_nodes):
        if not succs[n.node_id]:
            lf[n.node_id] = makespan
        else:
            lf[n.node_id] = min(ls[s] for s in succs[n.node_id])
        ls[n.node_id] = lf[n.node_id] - max(0.0, n.duration_s)

    # Identify wall-clock overlapping parallel siblings
    scheduled: list[ActionNode] = []
    sum_dur = 0.0
    for n in raw_nodes:
        s_i, e_i = es[n.node_id], ef[n.node_id]
        sum_dur += max(0.0, n.duration_s)
        par = [
            other.node_id
            for other in raw_nodes
            if other.node_id != n.node_id
            and n.duration_s > 1e-4
            and other.duration_s > 1e-4
            and min(e_i, ef[other.node_id]) - max(s_i, es[other.node_id]) > 1e-4
        ]
        is_crit = (abs(ls[n.node_id] - s_i) < 1e-4) and (n.duration_s > 1e-4 or makespan < 1e-4)
        scheduled.append(
            ActionNode(
                node_id=n.node_id,
                label=n.label,
                depends_on=list(n.depends_on),
                parallel_with=par,
                start_s=round(s_i, 4),
                end_s=round(e_i, 4),
                duration_s=round(max(0.0, n.duration_s), 4),
                empirical_mean_s=round(max(0.0, n.duration_s), 4),
                empirical_p90_s=round(max(0.0, n.duration_s), 4),
                is_critical_path=is_crit,
                source=n.source,
            )
        )

    parallel_saved = max(0.0, sum_dur - makespan)
    return scheduled, float(makespan), float(sum_dur), float(parallel_saved)


def movement_distance(waypoints: Sequence[Vec3], path: ClassifiedPath | None) -> float:
    """Horizontal distance on verified walkable grades, 3D on other transitions.

    Keep geometric distances untouched for reporting. A vertical shortcut must
    never become free just because the navigation labels it as a ramp.
    """
    if not path or not path.segments or list(waypoints) != path.waypoints:
        return path_geometry_metrics(waypoints)[0]
    if len(path.segments) != len(waypoints) - 1:
        return path_geometry_metrics(waypoints)[0]
    total = 0.0
    for seg in path.segments:
        horizontal = math.dist(seg.start[:2], seg.end[:2])
        rise = abs(seg.end[2] - seg.start[2])
        # Mirage A stairs measured ~0.80 rise/run. Leave steeper or
        # explicitly airborne/ladder segments on their own model.
        if seg.supported_grade and seg.kind in ("flat", "ramp_climb") and rise <= 0.81 * horizontal:
            total += horizontal
        else:
            total += math.hypot(horizontal, rise)
    return total


def _compute_terrain_overhead_nodes(
    classified_path: ClassifiedPath | None,
    wish_v: float,
    base_move_dep: str,
) -> list[_RawNode]:
    """Estimate extra time for non-ground transitions. These are heuristic costs."""
    if classified_path is None or not classified_path.segments:
        return []
    extra: list[_RawNode] = []
    v_eff = max(80.0, wish_v)
    lad_delta = 0.0
    crouch_delta = 0.0
    jump_delta = 0.0
    drop_delta = 0.0
    ramp_delta = 0.0

    for seg in classified_path.segments:
        if seg.kind == "ladder_climb":
            # Source 2 ladder vertical climb (~185 hu/s effective straight climb) + mount/dismount (~0.25s)
            t_lad = max(abs(seg.dz_hu), seg.dist_3d_hu) / 185.0 + 0.25
            t_base = seg.dist_3d_hu / v_eff
            lad_delta += max(0.15, t_lad - t_base)
        elif seg.kind == "crouch_tunnel":
            t_cr = seg.dist_3d_hu / (0.34 * v_eff)
            t_base = seg.dist_3d_hu / v_eff
            crouch_delta += max(0.05, t_cr - t_base)
        elif seg.kind == "jump_up":
            # In Source 2, a running jump preserves horizontal wish_v in midair; only sv_staminalandcost applies.
            jump_delta += 0.10 if abs(seg.dz_hu) < 52.0 else 0.18
        elif seg.kind == "drop_down":
            t_fall = math.sqrt(2.0 * abs(seg.dz_hu) / 800.0)
            land_slow = 0.18 if abs(seg.dz_hu) >= 110.0 else 0.04
            t_base = seg.dist_3d_hu / v_eff
            drop_delta += max(0.0, t_fall + land_slow - t_base)
        elif seg.kind == "ramp_climb":
            # Source 2 PM_StepSlideMove preserves horizontal wish_v on stairs/ramps (zero uphill speed drag).
            ramp_delta += 0.0

    prev = base_move_dep
    if lad_delta > 1e-3:
        extra.append(
            _RawNode(
                "terrain_ladder",
                f"Ladder estimate ({classified_path.num_ladders} ladder(s), {classified_path.ladder_climb_hu:.0f} hu @ 185 hu/s + 0.25 s each)",
                lad_delta,
                depends_on=[prev],
                source="source2_terrain_physics",
                scalable_by_empirical=True,
            )
        )
        prev = "terrain_ladder"
    if crouch_delta > 1e-3:
        extra.append(
            _RawNode(
                "terrain_crouch",
                f"Forced-crouch tunnel ({classified_path.crouch_dist_hu:.0f} hu @ 34% speed)",
                crouch_delta,
                depends_on=[prev],
                source="source2_terrain_physics",
                scalable_by_empirical=True,
            )
        )
        prev = "terrain_crouch"
    if jump_delta > 1e-3:
        extra.append(
            _RawNode(
                "terrain_jump",
                f"Vertical jump / ledge vault ({classified_path.num_jumps} jump(s))",
                jump_delta,
                depends_on=[prev],
                source="source2_terrain_physics",
                scalable_by_empirical=True,
            )
        )
        prev = "terrain_jump"
    if drop_delta > 1e-3:
        extra.append(
            _RawNode(
                "terrain_drop",
                f"Vertical drop & landing recovery ({classified_path.num_drops} drop(s), -{classified_path.drop_height_hu:.0f} hu)",
                drop_delta,
                depends_on=[prev],
                source="source2_terrain_physics",
                scalable_by_empirical=True,
            )
        )
        prev = "terrain_drop"
    if ramp_delta > 0.02:
        extra.append(
            _RawNode(
                "terrain_ramp",
                f"Stairs / ramp elevation climb (+{classified_path.elevation_gain_hu:.0f} hu)",
                ramp_delta,
                depends_on=[prev],
                source="source2_terrain_physics",
                scalable_by_empirical=True,
            )
        )
    return extra


def build_action_graph(
    actor: PlayerSnapshot,
    goal_pos: Vec3,
    waypoints_to_goal: Sequence[Vec3],
    already_has_los: bool,
    action: TacticalAction,
    stop_mode: str = "counter_strafe",
    phys: PhysicsConstants = DEFAULT_PHYSICS,
    classified_path: ClassifiedPath | None = None,
) -> ScheduledActionGraph:
    """Construct and schedule the sequential + parallel action model for a CS2 action."""
    wspec = get_weapon_spec(actor.weapon)
    knife = get_weapon_spec("knife")
    flash = get_weapon_spec("flashbang")
    breakeven = knife_switch_breakeven_distance(wspec)

    dist_to_goal = movement_distance(waypoints_to_goal, classified_path)
    init_speed = math.hypot(actor.vel[0], actor.vel[1])

    # Projected velocity along first path segment
    if len(waypoints_to_goal) >= 2:
        dx = waypoints_to_goal[1][0] - actor.pos[0]
        dy = waypoints_to_goal[1][1] - actor.pos[1]
        dn = math.hypot(dx, dy)
        proj_speed = (actor.vel[0] * dx + actor.vel[1] * dy) / dn if dn > 1e-3 else 0.0
        desired_yaw = bearing_yaw_deg(actor.pos, waypoints_to_goal[1])
    else:
        proj_speed = init_speed
        desired_yaw = bearing_yaw_deg(actor.pos, goal_pos)

    if already_has_los:
        desired_yaw = bearing_yaw_deg(actor.pos, goal_pos)

    init_turn_deg = shortest_angle_delta_deg(actor.yaw, desired_yaw)
    if math.dist(actor.pos[:2], goal_pos[:2]) < 1e-6 and dist_to_goal < 1e-6:
        init_turn_deg = 0.0
    turn_full_s = 0.0 if init_turn_deg < 8.0 else phys.human_turn_latency_s + init_turn_deg / phys.human_turn_rate_deg_s
    # In CS2, player starts accelerating after ~35% of initial flick; remaining 65% overlaps movement!
    turn_blocking_s = turn_full_s * 0.35
    turn_overlap_s = turn_full_s * 0.65

    raw: list[_RawNode] = []

    # 1. Disengage / posture / blind recovery at t = 0
    disengage_parts: list[str] = []
    disengage_s = 0.0
    staying = already_has_los and action != TacticalAction.FLASH_SUPPORT
    if actor.is_scoped and not staying:
        disengage_s += wspec.unscope_time
        disengage_parts.append("unscope")
    if actor.is_crouching and not staying and action != TacticalAction.HOLD_ANGLE:
        disengage_s += 0.09
        disengage_parts.append("stand_up")
    if actor.flash_blind_remaining_s > 0.25:
        disengage_s += 0.65 * actor.flash_blind_remaining_s
        disengage_parts.append("flash_recovery")

    if disengage_s > 1e-4:
        raw.append(
            _RawNode(
                "disengage",
                f"Disengage ({', '.join(disengage_parts)})",
                disengage_s,
                depends_on=[],
                source="source2_model",
            )
        )
    pre_move_deps: list[str] = ["disengage"] if disengage_s > 1e-4 else []

    # Initial mouse turn split into blocking reaction + movement-overlapped flick
    if turn_blocking_s > 1e-4 and (stop_mode != "none" or dist_to_goal > 0):
        raw.append(
            _RawNode(
                "turn_react",
                f"Initial turn reaction ({init_turn_deg:.0f} deg, blocking 35%)",
                turn_blocking_s,
                depends_on=list(pre_move_deps),
                source="source2_model",
            )
        )
        raw.append(
            _RawNode(
                "turn_followthrough",
                f"Turn follow-through ({init_turn_deg:.0f} deg, parallel with move)",
                turn_overlap_s,
                depends_on=["turn_react"],
                source="source2_model",
            )
        )
        move_start_deps = ["turn_react"]
    else:
        move_start_deps = list(pre_move_deps)

    # Helper to compute stop + aim settle nodes
    def _append_stop_and_aim(
        terminal_v: float,
        move_dep: str,
        weapon_ready_dep: str | None = None,
    ) -> None:
        if stop_mode == "none":
            return
        if stop_mode == "natural_release":
            stop_s = natural_decel_stop_time(terminal_v, wspec.max_speed, phys)
            stop_lbl = f"Natural key-release decel (v={terminal_v:.0f}->{0.34*wspec.max_speed:.0f} hu/s)"
        else:
            stop_s = counter_strafe_stop_time(terminal_v, wspec.max_speed, phys)
            stop_lbl = f"Counter-strafe stop (v={terminal_v:.0f}->{0.34*wspec.max_speed:.0f} hu/s)"

        stop_deps = [move_dep]
        if stop_s > 1e-4:
            raw.append(_RawNode("decel_stop", stop_lbl, stop_s, depends_on=stop_deps, source="source2_model"))
            aim_deps = ["decel_stop"]
        else:
            aim_deps = [move_dep]

        if weapon_ready_dep is not None and weapon_ready_dep not in aim_deps:
            aim_deps.append(weapon_ready_dep)
        if any(n.node_id == "turn_followthrough" for n in raw):
            aim_deps.append("turn_followthrough")

        if wspec.slot in ("melee", "utility"):
            return
        need_scope = wspec.scope_time > 0 and (not actor.is_scoped or not staying)
        aim_s = wspec.scope_time if need_scope else 0.08
        aim_lbl = f"{wspec.name.upper()} scope-in and settle" if need_scope else "Crosshair settle"
        raw.append(_RawNode("aim_settle", aim_lbl, aim_s, depends_on=aim_deps, source="action_model"))

    # Reload / ongoing weapon deploy may complete in parallel with movement.
    active_weapon_ready_dep: str | None = None
    pending_ready_s = max(0.0, actor.weapon_deploy_remaining_s)
    if actor.is_reloading:
        pending_ready_s = max(pending_ready_s, actor.reload_remaining_s)
    if stop_mode != "none" and pending_ready_s > 1e-4 and (staying or action in (TacticalAction.RIFLE_MOVE, TacticalAction.SHIFT_WALK_MOVE, TacticalAction.HOLD_ANGLE)):
        raw.append(
            _RawNode(
                "weapon_ready_init",
                "Finish reload / weapon deploy (parallel with movement)",
                pending_ready_s,
                depends_on=[],
                source="source2_model",
            )
        )
        active_weapon_ready_dep = "weapon_ready_init"

    # 2. Action-specific DAG branches
    status = "ok"
    if classified_path is not None and not classified_path.reachable:
        status = "unreachable"
    elif action == TacticalAction.HOLD_ANGLE:
        if already_has_los:
            _append_stop_and_aim(init_speed, move_start_deps[-1] if move_start_deps else "", active_weapon_ready_dep)
            # Clean empty dependency string if no prior nodes
            for n in raw:
                n.depends_on = [d for d in n.depends_on if d]
        else:
            status = "no_los"
    elif action == TacticalAction.FLASH_SUPPORT:
        if not actor.has_flash:
            status = "no_flash"
        else:
            status = "unverified_throw"
            throw_move_dist = min(dist_to_goal * 0.30, 220.0)
            t_move, _ = simulate_1d_travel_time(throw_move_dist, proj_speed, wspec.max_speed, phys)
            # PARALLEL: moving to lineup spot & deploying flashbang happen at the same time!
            if t_move > 1e-4:
                raw.append(
                    _RawNode(
                        "move_throw_pos",
                        f"Step to flash lineup ({throw_move_dist:.0f} hu, parallel with flash equip)",
                        t_move,
                        depends_on=list(move_start_deps),
                        scalable_by_empirical=True,
                    )
                )
            raw.append(
                _RawNode(
                    "equip_flash",
                    "Equip flashbang (parallel with step)",
                    flash.deploy_time,
                    depends_on=list(pre_move_deps),
                )
            )
            pin_deps = ["equip_flash"] + (["move_throw_pos"] if t_move > 1e-4 else [])
            raw.append(_RawNode("pull_pin", "Pull flash pin & release", flash.pin_pull_time, depends_on=pin_deps))
            raw.append(
                _RawNode(
                    "flash_fuse",
                    "Flashbang flight & detonation fuse",
                    flash.fuse_time,
                    depends_on=["pull_pin"],
                )
            )
    elif action == TacticalAction.KNIFE_SWITCH_MOVE:
        if already_has_los and dist_to_goal < 16.0:
            _append_stop_and_aim(init_speed, move_start_deps[-1] if move_start_deps else "", active_weapon_ready_dep)
            for n in raw:
                n.depends_on = [d for d in n.depends_on if d]
        else:
            already_knife = actor.weapon == "knife"
            # Switch-to-knife input (~0.05s) runs parallel with turn_react if not already holding knife
            if not already_knife:
                raw.append(
                    _RawNode(
                        "switch_to_knife",
                        "Quick-switch to knife (parallel with turn)",
                        0.05,
                        depends_on=list(pre_move_deps),
                    )
                )
                knife_deps = list(dict.fromkeys(move_start_deps + ["switch_to_knife"]))
            else:
                knife_deps = list(move_start_deps)

            # Estimated switch-back point: switch back `deploy_time * weapon.max_speed` BEFORE arrival
            # so primary weapon deploys IN PARALLEL with the final movement leg!
            need_primary_at_end = (stop_mode != "none") and (not already_knife)
            deploy_dist = (wspec.deploy_time * wspec.max_speed) if need_primary_at_end else 0.0

            if not need_primary_at_end or dist_to_goal > deploy_dist + 30.0:
                knife_dist = dist_to_goal - deploy_dist
                t_knife, v_mid = simulate_1d_travel_time(knife_dist, proj_speed, knife.max_speed, phys)
                raw.append(
                    _RawNode(
                        "move_knife_leg",
                        f"Knife sprint leg ({knife_dist:.0f} hu @ {knife.max_speed:.0f} hu/s)",
                        t_knife,
                        depends_on=knife_deps,
                        scalable_by_empirical=True,
                    )
                )
                terr_nodes = _compute_terrain_overhead_nodes(classified_path, knife.max_speed, "move_knife_leg")
                raw.extend(terr_nodes)
                after_knife_dep = terr_nodes[-1].node_id if terr_nodes else "move_knife_leg"
                if need_primary_at_end:
                    t_dep_move, term_v = simulate_1d_travel_time(deploy_dist, v_mid, wspec.max_speed, phys)
                    # PARALLEL BRANCHES: moving final leg AND weapon deploy animation run simultaneously!
                    raw.append(
                        _RawNode(
                            "move_deploy_leg",
                            f"Final leg during weapon draw ({deploy_dist:.0f} hu @ {wspec.max_speed:.0f} hu/s)",
                            t_dep_move,
                            depends_on=[after_knife_dep],
                            scalable_by_empirical=True,
                        )
                    )
                    raw.append(
                        _RawNode(
                            "deploy_primary",
                            f"Deploy {wspec.name} (parallel with final leg)",
                            wspec.deploy_time,
                            depends_on=[after_knife_dep],
                        )
                    )
                    _append_stop_and_aim(term_v, "move_deploy_leg", weapon_ready_dep="deploy_primary")
                else:
                    _append_stop_and_aim(v_mid, after_knife_dep)
            else:
                # Distance too short to hide full deploy: brief knife sprint (~35% dist @ 250 hu/s),
                # then swapping back immediately caps speed at primary max_speed while deploy finishes AFTER arrival!
                d_k_short = min(dist_to_goal, max(20.0, dist_to_goal * 0.35))
                d_r_short = max(0.0, dist_to_goal - d_k_short)
                t_k_s, v_mid_s = simulate_1d_travel_time(d_k_short, proj_speed, knife.max_speed, phys)
                t_r_s, term_v = simulate_1d_travel_time(d_r_short, v_mid_s, wspec.max_speed, phys)
                raw.append(
                    _RawNode(
                        "move_knife_leg",
                        f"Short knife burst ({d_k_short:.0f} hu @ {knife.max_speed:.0f} hu/s — below {breakeven:.0f} hu breakeven)",
                        t_k_s,
                        depends_on=knife_deps,
                        scalable_by_empirical=True,
                    )
                )
                raw.append(
                    _RawNode(
                        "move_deploy_leg",
                        f"Remaining move at {wspec.name} speed ({d_r_short:.0f} hu @ {wspec.max_speed:.0f} hu/s)",
                        t_r_s,
                        depends_on=["move_knife_leg"],
                        scalable_by_empirical=True,
                    )
                )
                raw.append(
                    _RawNode(
                        "deploy_primary",
                        f"Deploy {wspec.name} (blocks firing after arrival on short move)",
                        wspec.deploy_time,
                        depends_on=["move_knife_leg"],
                    )
                )
                extra = _compute_terrain_overhead_nodes(classified_path, wspec.max_speed, "move_deploy_leg")
                raw.extend(extra)
                _append_stop_and_aim(term_v, extra[-1].node_id if extra else "move_deploy_leg", "deploy_primary")
    else:
        # RIFLE_MOVE or SHIFT_WALK_MOVE
        walking = action == TacticalAction.SHIFT_WALK_MOVE or actor.is_walking
        wish_v = wspec.walk_speed if walking else wspec.max_speed
        mode_lbl = "Shift-walk" if walking else f"{wspec.name} run"
        if already_has_los and dist_to_goal < 16.0:
            _append_stop_and_aim(init_speed, move_start_deps[-1] if move_start_deps else "", active_weapon_ready_dep)
            for n in raw:
                n.depends_on = [d for d in n.depends_on if d]
        else:
            t_move, term_v = simulate_1d_travel_time(dist_to_goal, proj_speed, wish_v, phys)
            raw.append(
                _RawNode(
                    "move_primary_leg",
                    f"{mode_lbl} ({dist_to_goal:.0f} hu @ {wish_v:.0f} hu/s)",
                    t_move,
                    depends_on=list(move_start_deps),
                    scalable_by_empirical=True,
                )
            )
            terr_nodes = _compute_terrain_overhead_nodes(classified_path, wish_v, "move_primary_leg")
            raw.extend(terr_nodes)
            after_move_dep = terr_nodes[-1].node_id if terr_nodes else "move_primary_leg"
            # Only the standing AK run was controlled in the TickLab matrix.
            if classified_path and not walking and action == TacticalAction.RIFLE_MOVE and wspec.name == "ak47":
                segments = classified_path.segments
                turn_loss = sum(
                    ground_turn_loss(seg.turn_entry_deg, seg.dist_xy_hu, wish_v, phys)
                    for prev, seg in zip(segments, segments[1:])
                    if {prev.kind, seg.kind} <= {"flat", "ramp_climb"}
                )
                if turn_loss > 1e-4:
                    raw.append(_RawNode(
                        "terrain_turn", "Ground turns (full-speed entry estimate)", turn_loss,
                        depends_on=[after_move_dep], source="ground_turn_estimate",
                    ))
                    after_move_dep = "terrain_turn"
            _append_stop_and_aim(term_v, after_move_dep, weapon_ready_dep=active_weapon_ready_dep)

    if status not in ("ok", "unverified_throw"):
        raw.clear()
    if not raw:
        raw.append(_RawNode(status, "No elapsed time" if status == "ok" else status, 0.0))

    # Clean any accidental duplicate dependencies
    for n in raw:
        n.depends_on = list(dict.fromkeys(d for d in n.depends_on if d))

    scheduled, makespan, sum_dur, par_saved = schedule_dag(raw)

    # Split critical-path time into scalable movement/execution portion vs fixed animation overhead
    raw_map = {n.node_id: n for n in raw}
    scalable_crit = sum(n.duration_s for n in scheduled if n.is_critical_path and raw_map[n.node_id].scalable_by_empirical)
    fixed_crit = max(0.0, makespan - scalable_crit)

    return ScheduledActionGraph(
        nodes=scheduled, status=status,
        critical_path_s=round(makespan, 4),
        sum_durations_s=round(sum_dur, 4),
        parallel_saved_s=round(par_saved, 4),
        scalable_critical_s=round(scalable_crit, 4),
        fixed_critical_s=round(fixed_crit, 4),
        knife_breakeven_hu=round(float(breakeven), 1) if math.isfinite(breakeven) else 9999.0,
    )

"""Timing Atlas Core Calculator & Callout Resolver.

Given a map, start/end (coordinates OR callout names), orientation, weapon, and movement state,
computes:
  1. Real CS2 NavMesh walkable shortest path + 3D BVH first-LOS truncation
  2. Exact sequential/parallel Action DAG theoretical minimum time
  3. Conditioned empirical mean, median (P50), P90, std, sample count `n`, and provenance
  4. Detailed per-action timeline showing parallel overlaps & critical path
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from cs2_timing.atlas.answer import summarize
from cs2_timing.atlas.param_bank import LOW_SAMPLE_N, SUFFICIENT_N, TimingParameterBank
from cs2_timing.atlas.inputs import coordinates, check_position, exact_archive_endpoints, normalize
from cs2_timing.atlas.planner import plan_actions
from cs2_timing.atlas.schema import ActionNode, AtlasQuery, AtlasResult
from cs2_timing.atlas.windows import verified_alternative
from cs2_timing.atlas.trajectory import observed_search, route_comparison
from cs2_timing.geometry import (
    MapContext,
    check_oriented_3d_los,
    compute_sightline_opportunity_cost,
    find_nearest_walkable_point,
    load_map_context,
)
from cs2_timing.geometry.callouts import list_map_callouts
from cs2_timing.geometry.engine_visibility import with_world
from cs2_timing.physics.weapons import get_weapon_spec
from cs2_timing.types import PlayerSnapshot, TacticalAction, Vec3


def resolve_location(ctx: MapContext, loc: Vec3 | str, *, allow_one_way_start: bool = False, preserve_coordinates: bool = False) -> tuple[Vec3, str]:
    """Resolve either `(x, y, z)`, `'x,y,z'`, or a callout name (e.g. 'PalaceInterior') to walkable Vec3."""
    xyz = coordinates(loc)
    if xyz is not None:
        check_position(ctx, xyz)
        pt = xyz if preserve_coordinates else find_nearest_walkable_point(
            ctx, xyz, allow_one_way_start=allow_one_way_start)
        return pt, ctx.place_name(pt)

    s = str(loc).strip()
    # Callout lookup (exact case-insensitive first, then substring match)
    target_low = s.lower().replace(" ", "").replace("_", "")
    if not target_low:
        raise ValueError("A callout name or x,y,z is required")
    callouts = list_map_callouts(ctx.map_name, include_one_way_starts=allow_one_way_start)
    for item in callouts:
        c_low = str(item["callout"]).lower().replace(" ", "").replace("_", "")
        if c_low == target_low:
            pos = item["pos"]
            return (float(pos[0]), float(pos[1]), float(pos[2])), str(item["callout"])  # type: ignore[index]

    matches = [
        item
        for item in callouts
        if target_low in str(item["callout"]).lower().replace(" ", "").replace("_", "")
    ]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous callout '{loc}'. Choose: " + ", ".join(str(m["callout"]) for m in matches))
    if matches:
        best = matches[0]
        pos = best["pos"]
        return (float(pos[0]), float(pos[1]), float(pos[2])), str(best["callout"])  # type: ignore[index]

    avail = ", ".join(str(x["callout"]) for x in callouts[:15])
    raise ValueError(f"Unknown callout '{loc}' on {ctx.map_name}. Examples: {avail}")


class TimingAtlasCalculator:
    """Main Timing Atlas engine combining real CS2 geometry, Source-2 DAG physics, and empirical bank."""

    def __init__(self, bank: TimingParameterBank | None = None, bank_dir: Path | None = None) -> None:
        self.bank = bank if bank is not None else TimingParameterBank.load(bank_dir)

    def calculate(self, query: AtlasQuery) -> AtlasResult:
        t0 = time.perf_counter()
        full_reload = query.is_reloading and not query.reload_remaining_s
        query = normalize(query)
        ctx = with_world(load_map_context(query.map_name),query.visibility_state)
        start_pos, start_callout = resolve_location(ctx, query.start, allow_one_way_start=True, preserve_coordinates=query.preserve_coordinates)
        end_pos, end_callout = resolve_location(ctx, query.end, allow_one_way_start=False, preserve_coordinates=query.preserve_coordinates)

        exact = exact_archive_endpoints(query, start_pos, end_pos)
        snapped = any(coordinates(request) not in (None, pos)
                      for request, pos in ((query.start, start_pos), (query.end, end_pos)))
        weapon = query.weapon
        action = TacticalAction(query.action)

        actor = PlayerSnapshot(
            player_id="atlas_actor",
            team="T",
            role="actor",
            pos=start_pos,
            vel=query.vel,
            yaw=query.yaw,
            pitch=query.pitch,
            weapon=weapon,
            is_crouching=(query.posture == "crouch"),
            is_walking=(query.posture == "walk"),
            is_scoped=(query.posture == "scoped"),
            is_reloading=query.is_reloading,
            reload_remaining_s=query.reload_remaining_s,
            weapon_deploy_remaining_s=query.weapon_deploy_remaining_s,
            flash_blind_remaining_s=query.flash_blind_remaining_s,
            has_flash=query.has_flash,
        )

        # 1. Exact real-map NavMesh path, terrain classification & orientation-aware 3D BVH LOS
        plan = plan_actions(ctx, actor, end_pos, [action], goal_mode=query.goal_mode,
                            stop_mode=query.stop_mode, route_mode=query.route_mode,
                            target_crouching=query.target_crouching, include_motion=query.include_motion,
                            allow_evidence=exact)[action]
        full_dist, classified, dag = plan.full_dist, plan.path, plan.graph
        wps_goal, already_los = classified.waypoints, plan.already_los
        goal_pt = wps_goal[-1]
        direct_dist = math.dist(start_pos, end_pos)

        oriented = check_oriented_3d_los(
            ctx,
            start_pos,
            query.yaw,
            query.pitch,
            end_pos,
            observer_crouching=actor.is_crouching,
            target_crouching=query.target_crouching,
            hfov_deg=40.0 if actor.is_scoped else 106.0,
        )

        dist_to_goal = classified.total_dist_hu

        from cs2_timing.physics.kinematics import path_geometry_metrics

        _, total_turn_deg, elev_gain, elev_drop = path_geometry_metrics(wps_goal)
        lost_ratio, _ = compute_sightline_opportunity_cost(ctx, start_pos, goal_pt) if action != TacticalAction.HOLD_ANGLE else (0.0, [])

        # Only observed movement classes can be calibrated.
        cal = self.bank.lookup(
            goal_mode=query.goal_mode,
            map_name=query.map_name,
            action=action.value,
            weapon=weapon,
            total_turn_deg=total_turn_deg,
            elevation_gain_hu=elev_gain,
            dist_hu=dist_to_goal if dist_to_goal > 20.0 else full_dist,
            source_preference=query.source_preference,
        )

        # Re-schedule every branch. Scaling can change which dependency
        # dominates, e.g. drawing a weapon while moving the last few metres.
        theory_min = dag.critical_path_s
        calibrated = dag.status == "ok" and any(n.node_id.startswith("move_") and n.duration_s > 0 for n in dag.nodes)
        if not calibrated:
            cal = cal.model_copy(update={
                "source": "not_applicable", "matched_bucket_key": "",
                "sample_n": 0, "matched_level": -1, "sufficiency": "missing",
                "recommended_experiment": None, "ratio_mean": 1.0, "ratio_median": 1.0,
                "ratio_p90": 1.0, "ratio_std": 0.0, "shrinkage_weight": 0.0, "all_sources_summary": {},
            })

        # These are movement ratios, never distributions of observed shots. Training
        # examples outside 50 hu / 0.15..12 seconds were excluded by _ingest_meta_table.
        if not calibrated:
            support = "not_applicable"
        elif cal.sample_n < LOW_SAMPLE_N or cal.sufficiency == "missing":
            support = "insufficient_data"
        elif cal.matched_level < 3:
            support = "coarse_only"
        elif dist_to_goal < 50 or not 0.15 <= (dag.first_los_s or 0) <= 12:
            support = "outside_sample_range"
        elif cal.sample_n < SUFFICIENT_N or cal.sufficiency != "sufficient":
            support = "mean_only"
        else:
            support = "modelled_distribution"
        mean_ok = support in ("mean_only", "modelled_distribution")
        distribution_ok = support == "modelled_distribution"

        def duration(node, ratio):
            return node.duration_s * (max(1.0, ratio) if node.node_id.startswith(("move_", "terrain_")) else 1.0)

        def completion(ratio):
            ends = {}
            for node in dag.nodes:
                ends[node.node_id] = max((ends[k] for k in node.depends_on), default=0.0) + duration(node, ratio)
            return max(theory_min, max(ends.values(), default=0.0)) if ratio > 1 else theory_min

        emp_mean = completion(cal.ratio_mean)
        emp_med = completion(cal.ratio_median)
        emp_p90 = max(emp_mean, emp_med, completion(cal.ratio_p90))
        emp_std = dag.scalable_critical_s * cal.ratio_std
        timeline: list[ActionNode] = []
        for node in dag.nodes:
            scales = node.node_id.startswith(("move_", "terrain_"))
            from_bank = scales and mean_ok
            timeline.append(node.model_copy(update={
                "empirical_mean_s": round(duration(node, cal.ratio_mean), 4) if mean_ok or not scales else None,
                "empirical_p90_s": round(duration(node, cal.ratio_p90), 4) if distribution_ok or not scales else None,
                "source": f"param_bank:{cal.source}" if from_bank else node.source,
            }))

        executions = observed_search(ctx, actor, end_pos, action, query) if exact else []
        comparison = route_comparison(ctx, actor, end_pos, action, query) if exact else None
        missing = dag.status not in ("ok", "unverified_throw")
        repeated = min(
            (c for c in plan.candidates if c.status == "repeat_verified" and c.observed_shot_s is not None),
            key=lambda c: (c.observed_shot_s, c.observed_los_s, c.equivalent_to is not None),
            default=None,
        )
        result = AtlasResult(
            inputs=query,
            map_name=query.map_name,
            action=action.value,
            goal_mode=query.goal_mode,
            stop_mode=query.stop_mode,
            weapon=weapon,
            posture=query.posture,
            start_pos=start_pos,
            start_callout=start_callout,
            end_pos=end_pos,
            end_callout=end_callout,
            goal_point=goal_pt,
            already_has_los=already_los,
            path_distance_hu=round(full_dist, 1),
            distance_to_goal_hu=round(dist_to_goal, 1),
            direct_distance_hu=round(direct_dist, 1),
            num_waypoints=len(wps_goal),
            total_turn_deg=round(total_turn_deg, 1),
            elevation_gain_hu=round(elev_gain, 1),
            elevation_drop_hu=round(elev_drop, 1),
            num_ladders=classified.num_ladders,
            num_jumps=classified.num_jumps,
            num_drops=classified.num_drops,
            num_crouch_segments=classified.num_crouch_segments,
            path_reachable=classified.reachable,
            status=dag.status, route_via=plan.via, candidate_count=plan.candidate_count,
            candidates=plan.candidates, visibility_state=query.visibility_state,
            executed_routes=executions,
            route_comparison=comparison,
            fastest_repeat_via=repeated.via if repeated else None,
            verified_alternative=verified_alternative(plan.candidates,repeated),
            direct_route_s=plan.direct_route_s,
            first_los_s=dag.first_los_s if query.goal_mode == "first_los" else None,
            ready_to_fire_s=dag.critical_path_s if dag.status == "ok" and query.stop_mode != "none"
                and get_weapon_spec(weapon).slot not in ("melee", "utility") else None,
            oriented_los_exposure=oriented.exposure_type,
            oriented_los_in_fov=oriented.in_fov,
            sightlines_lost_ratio=round(lost_ratio, 3),
            knife_breakeven_hu=dag.knife_breakeven_hu,
            theoretical_min_s=None if missing else round(theory_min, 3),
            empirical_mean_s=round(emp_mean, 3) if mean_ok else None,
            empirical_median_s=round(emp_med, 3) if distribution_ok else None,
            empirical_p90_s=round(emp_p90, 3) if distribution_ok else None,
            empirical_std_s=round(emp_std, 3) if distribution_ok else None,
            sum_subactions_s=round(dag.sum_durations_s, 3),
            parallel_time_saved_s=round(dag.parallel_saved_s, 3),
            calibration=cal,
            timeline=[] if missing else timeline,
            waypoints=list(wps_goal),
        )
        result.answer = summarize(result, support, snapped=snapped, full_reload=full_reload)
        if not query.include_motion:
            result.executed_routes = []
            result.route_comparison = None
        result.calc_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return result

    def compare_actions(
        self,
        base_query: AtlasQuery,
        actions: tuple[str, ...] = ("rifle_move", "knife_switch_move", "shift_walk_move", "flash_support"),
    ) -> list[AtlasResult]:
        """Compare multiple movement/utility plans from the exact same game state."""
        results = []
        seen = set()
        for action in actions:
            variant = base_query.model_copy(update={"action": action})
            effective = normalize(variant).action
            if effective not in seen:
                results.append(self.calculate(variant))
                seen.add(effective)
        return results

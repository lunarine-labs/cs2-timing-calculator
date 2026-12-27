"""Compile full NavMesh corridors for the controlled standing AK policy.

Waypoint indices are destinations in the uncut path. A contact (e.g. ladder
mount) is an engine event, never implied by the instruction.
"""

import math
from itertools import pairwise

from cs2_timing.geometry.navigation import analyze_path_terrain

from .schema import MotionStep


def compile_steps(ctx, corridor):
    terrain = iter(analyze_path_terrain(ctx, corridor).segments)
    steps = []
    for i, (a, b) in enumerate(pairwise(corridor), 1):
        if math.dist(a, b) < 1e-3:
            steps.append(
                MotionStep(
                    waypoint=i, end=b, terrain="duplicate", action="skip", turn_deg=0
                )
            )
            continue
        edge = next(terrain)
        kind = edge.kind
        action = "approach"
        caution = None
        mount = None
        if kind == "ladder_climb":
            indices = [ctx.nearest_area_index(p) for p in (a, b)]
            link = tuple(int(ctx.area_ids[k]) if k is not None else -1 for k in indices)
            if link in ctx.ladder_connected_pairs:
                action = "climb" if edge.dz_hu > 0 else "descend"
                caution = "mount_unconfirmed"
                if action == "climb":
                    mount = mount_options(ctx, a, b).get("narrow")
            else:
                caution = "vertical_link_unconfirmed"
        elif kind == "jump_up":
            action = "jump_duck"
            caution = "clearance_unconfirmed"
        elif kind == "crouch_tunnel":
            action = "crouch"
            caution = "entry_unconfirmed"
        elif kind == "drop_down":
            action = "descend"
            caution = "landing_unconfirmed"
        steps.append(
            MotionStep(
                waypoint=i,
                end=b,
                terrain=kind,
                action=action,
                turn_deg=edge.turn_entry_deg,
                caution=caution,
                mount_candidate=mount,
            )
        )
    return steps


def mount_options(ctx, start, end):
    """Competing steering hypotheses for one ladder with multiple exits."""
    lower, upper = (int(ctx.area_ids[ctx.nearest_area_index(p)]) for p in (start, end))
    bottom = ctx.nav.area(lower)
    ids = set(bottom["ladders_above"]) & set(ctx.nav.area(upper)["ladders_below"])
    if len(ids) != 1:
        return {}
    exits = sorted(
        b
        for a, b in ctx.ladder_connected_pairs
        if a == lower and ids.intersection(ctx.nav.area(b)["ladders_below"])
    )
    if len(exits) < 2:
        return {}
    narrow = min(exits, key=lambda i: (ctx.nav.area(i)["size"], i))
    center = tuple(
        sum(ctx.area_centroid(i)[k] for i in exits) / len(exits) for k in range(3)
    )
    return {"narrow": ctx.area_centroid(narrow), "center": center}


def ground_prefix(start, steps, limit, *, reset_at_turn=False):
    """Predict command-index transitions before any unresolved terrain.

    Ground-only XY projection. No position snapping or correction to truth.
    The diagnostic reset deliberately removes momentum at a waypoint.
    """
    from dataclasses import replace

    from cs2_timing.physics.motion import Command, MotionState, advance

    if limit < 1:
        raise ValueError("Positive tick budget required")
    state = MotionState(tuple(start))
    switches = {}
    for step in steps:
        if (
            step.action not in {"approach", "skip"}
            or step.terrain not in {"flat", "duplicate"}
            or abs(step.end[2] - start[2]) > 18
        ):
            return switches, "terrain"
        if switches and reset_at_turn:
            state = replace(state, vel=(0.0, 0.0, 0.0))
        while math.dist(step.end[:2], state.pos[:2]) >= 14:
            if state.tick >= limit:
                return switches, "budget"
            heading = math.degrees(
                math.atan2(step.end[1] - state.pos[1], step.end[0] - state.pos[0])
            )
            state = advance(state, Command(heading), floor_z=start[2])
        switches[step.waypoint] = state
    return switches, "end"


def propose_motion(ctx, corridor, candidate, limit=4096):
    """Optional diagnostic output, never an execution or readiness label."""
    steps = compile_steps(ctx, corridor)
    switches, stop = ground_prefix(corridor[0], steps, limit)
    for wp, state in switches.items():
        steps[wp - 1].projected_switch_tick = state.tick
        steps[wp - 1].projected_velocity = state.vel
    candidate.proposed_steps = steps
    candidate.projection_stop = stop


def controller_steps(steps, *, shared_mount=True):
    """Translate a proposed corridor into TickLab-local movement commands."""
    commands = []
    for index, step in enumerate(steps, 1):
        if step.waypoint != index:
            raise ValueError("Instructions must match the original waypoint order")
        command = {
            "Climb": step.action == "climb",
            "JumpDuck": step.action == "jump_duck",
            "Crouch": step.action == "crouch",
        }
        if shared_mount and step.action == "climb" and step.mount_candidate is not None:
            command.update(Mount=step.mount_candidate, MountJump=True, Exit="land")
        commands.append(command)
    return commands

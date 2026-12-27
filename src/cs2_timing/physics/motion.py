"""Experimental standing AK command rollout. No world collision or weapon oracle."""

from dataclasses import dataclass
from math import cos, hypot, isfinite, radians, sin

from cs2_timing.types import Vec3

from .kinematics import DEFAULT_PHYSICS, ground_velocity_tick
from .weapons import get_weapon_spec

DT = DEFAULT_PHYSICS.dt
SPEED = get_weapon_spec("ak47").max_speed


@dataclass(frozen=True)
class Command:
    yaw: float
    forward: int = 1
    jump: bool = False

    def __post_init__(self):
        if not isfinite(self.yaw) or self.forward not in (-1, 0, 1):
            raise ValueError("Expected yaw and a signed digital command")


@dataclass(frozen=True)
class MotionState:
    pos: Vec3
    vel: Vec3 = (0.0, 0.0, 0.0)
    grounded: bool = True
    pending: int = 0
    jump_edge: bool = False
    holding_jump: bool = False
    since_landing: int | None = None
    tick: int = 0
    impact_speed: float = 0.0

    @property
    def slow_on_ground(self):
        # Movement component only. LOS, clip, cooldown and settle are separate.
        return (
            self.grounded
            and hypot(*self.vel[:2]) <= SPEED * DEFAULT_PHYSICS.accurate_speed_ratio
        )


def advance(
    state: MotionState,
    cmd: Command,
    *,
    floor_z: float | None,
    air_cap: float = 30.0,
    phase_air: bool = True,
    recovery: bool = False,
    gravity: float = 800.0,
    impulse: float = 301.99338,
    air_accel: float = 12.0,
) -> MotionState:
    """A held button is delayed one command, the yaw is current.

    floor_z is a supplied support plane for this step, None means unsupported.
    Use a lower plane or None for a drop. Do not pass walls as floor heights.
    Optional landing response is a hypothesis using server cvars. since_landing=0
    identifies the contact for separate residual analysis.
    """
    if not isfinite(air_cap) or air_cap <= 0:
        raise ValueError("Expected positive air wish speed cap")
    x, y, z = state.pos
    if floor_z is not None and (not isfinite(floor_z) or floor_z > z + 1e-6):
        raise ValueError("Floor must be a support plane at or below the feet")
    vx, vy, vz = state.vel
    heading = cmd.yaw + (180 if state.pending < 0 else 0) if state.pending else None
    jump = state.grounded and state.jump_edge
    supported = state.grounded and floor_z is not None and abs(z - floor_z) <= 1e-6
    age = None
    impact = 0.0
    if supported and not jump:
        impact = state.impact_speed
        if recovery and state.since_landing == 0:
            # Experimental single impact impulse. No global stamina tuning.
            scale = (1 - min(80.0, impact * 0.05) / 100.0) ** 2
            vx *= scale
            vy *= scale
        ux, uy = ground_velocity_tick(vx, vy, heading, SPEED)
        uz = 0.0
        grounded = True
        if state.since_landing is not None:
            age = state.since_landing + 1
    else:
        if jump:
            vz = impulse
        ux, uy = vx, vy
        if heading is not None:
            dx, dy = cos(radians(heading)), sin(radians(heading))
            # Experimental low upward-speed phase, bracketed by onset sweeps.
            factor = 0.25 if phase_air and 0 < vz - gravity * DT / 2 < 140 else 1.0
            gain = max(
                0.0, min(factor * air_accel * SPEED * DT, air_cap - (vx * dx + vy * dy))
            )
            ux += dx * gain
            uy += dy * gain
        uz = vz - gravity * DT
        z += (vz + uz) * DT / 2
        grounded = floor_z is not None and uz <= 0 and z <= floor_z
        if grounded:
            impact = -uz
            z = floor_z
            uz = 0.0
            age = 0
    return MotionState(
        (x + (vx + ux) * DT / 2, y + (vy + uy) * DT / 2, z),
        (ux, uy, uz),
        grounded,
        cmd.forward,
        cmd.jump and not state.holding_jump,
        cmd.jump,
        age,
        state.tick + 1,
        impact,
    )

"""Source 2 movement kinematics and CS2 weapon mechanics."""

from cs2_timing.physics.kinematics import (
    PhysicsConstants,
    compute_kinematic_breakdown,
    counter_strafe_stop_time,
    knife_switch_breakeven_distance,
    natural_decel_stop_time,
    simulate_1d_travel_time,
)
from cs2_timing.physics.weapons import WeaponSpec, get_weapon_spec, list_weapons

__all__ = [
    "PhysicsConstants",
    "WeaponSpec",
    "compute_kinematic_breakdown",
    "counter_strafe_stop_time",
    "get_weapon_spec",
    "knife_switch_breakeven_distance",
    "list_weapons",
    "natural_decel_stop_time",
    "simulate_1d_travel_time",
]

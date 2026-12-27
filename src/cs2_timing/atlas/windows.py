"""Ground brake triggers using the existing movement kernel, in server ticks."""

import json
from functools import lru_cache
from pathlib import Path

from cs2_timing.physics.kinematics import DEFAULT_PHYSICS, ground_velocity_tick
from cs2_timing.physics.weapons import get_weapon_spec


@lru_cache(maxsize=1)
def window_trials():
    registry = Path(__file__).with_name("window_trials.json")
    return json.loads(registry.read_text()) if registry.exists() else {}


def verified_alternative(candidates, original):
    # Retain the original controller when a new policy cannot improve on it.
    choices = (
        trial
        for c in candidates
        for trial in c.execution_trials
        if trial.eligible
        and trial.repeatable
        and trial.successes == trial.clean == trial.attempts >= 3
        and trial.shot_s is not None
        and (original is None or trial.shot_s < original.observed_shot_s)
    )
    return min(choices, key=lambda t: (t.shot_s, t.id), default=None)


@lru_cache(maxsize=1)
def ak_brake_trigger():
    """Max-speed AK approach, one carried command, then sustained reverse input.

    Use a half-tick lead to round the ideal edge to the nearest discrete command.
    The resulting distance is a testable trigger, not a guaranteed stopping point.
    """
    speed = get_weapon_spec("ak47").max_speed
    dt = DEFAULT_PHYSICS.dt
    distance = speed * dt
    v = speed
    for _ in range(128):
        after, _ = ground_velocity_tick(v, 0, 180, speed)
        distance += (v + after) * dt / 2
        if after <= speed * DEFAULT_PHYSICS.accurate_speed_ratio:
            return round(distance + speed * dt / 2, 4)
        v = after
    raise ArithmeticError("No AK braking threshold within two seconds")

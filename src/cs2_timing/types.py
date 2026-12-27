"""Core data schemas with strict provenance tracking and temporal causality metadata."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class DataSource(str, Enum):
    """Explicit data provenance tag to prevent conflating real engine, simulated, and inferred data."""

    REAL_CS2_ENGINE = "real_cs2_engine"
    PHYSICS_SIM_3D = "physics_sim_3d"
    MODEL_INFERENCE = "model_inference"


class ScenarioType(str, Enum):
    SUPPORT_TRADE = "support_trade"
    ANGLE_REPOSITION = "angle_reposition"
    RETAKE_DEFUSE = "retake_defuse"
    SPAWN_CONTACT = "spawn_contact"
    CROSSFIRE_SYNC = "crossfire_sync"


class TacticalAction(str, Enum):
    RIFLE_MOVE = "rifle_move"
    KNIFE_SWITCH_MOVE = "knife_switch_move"
    SHIFT_WALK_MOVE = "shift_walk_move"
    FLASH_SUPPORT = "flash_support"
    HOLD_ANGLE = "hold_angle"


Vec3 = tuple[float, float, float]


class PlayerSnapshot(BaseModel):
    """Single-tick state of one player at time t <= t0."""

    player_id: str
    team: Literal["T", "CT"]
    role: Literal["actor", "teammate", "enemy"]
    pos: Vec3
    vel: Vec3 = (0.0, 0.0, 0.0)
    yaw: float = 0.0        # Degrees [-180, 180]
    pitch: float = 0.0      # Degrees [-89, 89]
    weapon: str = "ak47"
    hp: int = 100
    armor: int = 100
    is_crouching: bool = False
    is_walking: bool = False
    is_scoped: bool = False
    is_reloading: bool = False
    has_flash: bool = True
    has_smoke: bool = True
    has_defuse_kit: bool = False
    flash_blind_remaining_s: float = 0.0
    reload_remaining_s: float = 0.0
    weapon_deploy_remaining_s: float = 0.0
    under_fire: bool = False


class TimingScenario(BaseModel):
    """Causal decision-point scenario observed strictly up to decision time t0."""

    scenario_id: str
    episode_id: str
    map_name: str
    scenario_type: ScenarioType
    data_source: DataSource
    decision_time_s: float
    actor: PlayerSnapshot
    teammates: list[PlayerSnapshot] = Field(default_factory=list)
    enemies: list[PlayerSnapshot] = Field(default_factory=list)
    # Historical trajectory strictly for t <= t0: shape [H, 10] (x, y, z, vx, vy, vz, yaw_sin, yaw_cos, speed, crouching)
    actor_history: list[list[float]] = Field(default_factory=list)
    teammate_history: list[list[float]] = Field(default_factory=list)
    enemy_history: list[list[float]] = Field(default_factory=list)
    # Target tactical objective
    target_pos: Vec3
    target_callout: str = ""
    actor_callout: str = ""
    teammate_callout: str = ""
    bomb_planted: bool = False
    bomb_time_remaining_s: float = 40.0
    route_mode: Literal["direct", "fastest_los"] = "fastest_los"
    smoke_blocking_direct_los: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class KinematicBreakdown(BaseModel):
    """Deterministic Source-2 physics + real-map geometry breakdown for an action."""

    action: TacticalAction
    status: str = "ok"
    route_via: str = "direct"
    first_los_s: float | None = None
    path_distance_hu: float
    direct_distance_hu: float
    distance_to_first_los_hu: float
    first_los_point: Vec3
    num_waypoints: int
    total_turn_deg: float
    elevation_gain_hu: float
    elevation_drop_hu: float
    disengage_time_s: float
    turn_time_s: float
    move_time_s: float
    weapon_switch_overhead_s: float
    counter_strafe_time_s: float
    scope_or_aim_settle_s: float
    analytical_total_time_s: float
    already_has_los: bool
    sightlines_lost_ratio: float
    lost_callouts: list[str] = Field(default_factory=list)


class ActionRolloutLabel(BaseModel):
    """Ground-truth outcome observed strictly AFTER decision time t0 (t > t0)."""

    scenario_id: str
    episode_id: str
    action: TacticalAction
    data_source: DataSource
    realized_action_time_s: float
    realized_support_window_s: float
    feasible: int                    # 1 if realized_action_time_s <= realized_support_window_s else 0
    time_margin_s: float             # realized_support_window_s - realized_action_time_s (>0 means spare time)
    opportunity_cost_exposed: int    # 1 if leaving angle caused enemy flank/loss of held lane
    counterfactual_utility: float    # Net tactical value combining support success and opportunity cost


class ActionPrediction(BaseModel):
    """Probabilistic timing & counterfactual prediction for one candidate action.

    Explicitly separates all six timing quantities:
      1. physical_min_time_s          — Source-2 kinematic lower bound (constrains action time ONLY)
      2. action_time_q10/q50/q90_s    — Predicted Action Duration (maneuver completion time)
      3. time_to_useful_support_*_s   — Time to Useful Support (effective shootable LOS or flash impact)
      4. window_time_q10/q50/q90_s    — Support Opportunity Window (NEVER constrained by actor speed!)
      5. timing_margin_q50_s          — Timing Margin = window_q50 - useful_support_q50 (>0 spare, <0 short)
      6. feasibility_prob             — Support Feasibility Probability P(useful_support <= window)
    """

    action: TacticalAction
    data_source: DataSource = DataSource.MODEL_INFERENCE
    analytical: KinematicBreakdown
    physical_min_time_s: float = 0.0
    action_time_q10_s: float
    action_time_q50_s: float
    action_time_q90_s: float
    time_to_useful_support_q10_s: float | None = None
    time_to_useful_support_q50_s: float | None = None
    time_to_useful_support_q90_s: float | None = None
    window_time_q10_s: float
    window_time_q50_s: float
    window_time_q90_s: float
    timing_margin_q50_s: float = 0.0  # Positive = spare margin; negative = short by |margin| seconds
    time_deficit_q50_s: float        # Legacy alias: -timing_margin_q50_s (positive = short by X s)
    feasibility_prob: float          # Calibrated P(useful support arrives within opportunity window)
    opportunity_cost_prob: float
    expected_tactical_score: float
    eligible_for_recommendation: bool = True
    verdict: str


class TimingAnalysisReport(BaseModel):
    """Complete multi-action timing & counterfactual analysis output."""

    scenario_id: str
    map_name: str
    scenario_type: ScenarioType
    actor_callout: str
    teammate_callout: str
    target_callout: str
    model_name: str
    route_mode: str = "direct"
    probability_basis: str = "legacy model estimate, not recalibrated for selected routes"
    inference_latency_ms: float
    recommended_action: TacticalAction | None
    primary_verdict: str
    actions: list[ActionPrediction]

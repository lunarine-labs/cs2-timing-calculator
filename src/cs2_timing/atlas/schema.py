"""Typed schemas for Timing Atlas: CS2 Theoretical & Empirical Timing Calculator."""

from __future__ import annotations

from math import isfinite
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cs2_timing.types import Vec3

from .jump_uncertainty import JumpUncertainty


class AtlasQuery(BaseModel):
    """Input query for Timing Atlas action timing calculation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, revalidate_instances="always")
    map_name: str = "de_mirage"
    start: Vec3 | str = "PalaceInterior"
    end: Vec3 | str = "Connector"
    yaw: float = 0.0
    pitch: float = Field(0.0, ge=-90, le=90)
    preserve_coordinates: bool = True
    include_motion: bool = False
    target_crouching: bool = False
    visibility_state: Literal["default", "mesh_only", "connector_open"] = "default"
    route_mode: Literal["direct", "fastest_los"] = "fastest_los"
    vel: Vec3 = (0.0, 0.0, 0.0)
    weapon: str = "ak47"
    posture: Literal["stand", "walk", "crouch", "scoped"] = "stand"
    is_reloading: bool = False
    reload_remaining_s: float = Field(0.0, ge=0)
    weapon_deploy_remaining_s: float = Field(0.0, ge=0)
    flash_blind_remaining_s: float = Field(0.0, ge=0)
    deadline_s: float | None = Field(None, ge=0)
    deadline_event: Literal["auto", "arrival", "first_los", "ready", "shot"] = "auto"
    has_flash: bool = True
    action: Literal["rifle_move", "knife_switch_move", "shift_walk_move", "flash_support", "hold_angle"] = "rifle_move"
    goal_mode: Literal["arrive_point", "first_los"] = "first_los"
    stop_mode: Literal["counter_strafe", "natural_release", "none"] = "counter_strafe"
    source_preference: Literal["auto", "pro_match", "real_cs2_bot", "human_calib"] = "auto"


class ActionNode(BaseModel):
    """One atomic action inside the sequential/parallel execution DAG."""

    node_id: str
    label: str
    depends_on: list[str] = Field(default_factory=list)
    parallel_with: list[str] = Field(default_factory=list)
    start_s: float
    end_s: float
    duration_s: float
    empirical_mean_s: float | None
    empirical_p90_s: float | None
    is_critical_path: bool = False
    source: str = "source2_model"


class ConditionStat(BaseModel):
    """Aggregated empirical timing statistics for one conditioned bucket."""

    bucket_key: str
    level: int
    source: str
    goal_mode: str
    map_name: str
    action: str
    weapon_class: str
    terrain_bin: str
    dist_bin: str
    n: int
    ratio_mean: float
    ratio_median: float
    ratio_p90: float
    ratio_std: float
    residual_mean_s: float
    residual_median_s: float
    residual_p90_s: float
    residual_std_s: float
    sufficiency: Literal["sufficient", "low_sample", "missing"]


class CalibrationMatchInfo(BaseModel):
    """Exact provenance, hierarchy level, and shrinkage applied to one query."""

    source: str
    matched_level: int
    matched_bucket_key: str
    sample_n: int
    shrinkage_weight: float
    ratio_mean: float
    ratio_median: float
    ratio_p90: float
    ratio_std: float
    sufficiency: Literal["sufficient", "low_sample", "missing"]
    all_sources_summary: dict[str, dict[str, Any]] = Field(default_factory=dict)
    recommended_experiment: str | None = None


class ExecutionTrial(BaseModel):
    """Measured alternative controller, not a replacement for a theoretical prediction."""

    id: str
    via: str
    controls: dict[str, int | float | bool]
    trigger_point: Vec3 | None = None
    attempts: int
    clean: int
    successes: int
    repeatable: bool
    eligible: bool
    first_los_s: float | None = None
    threshold_s: float | None = None
    shot_s: float | None = None
    shot_point: Vec3 | None = None
    visible_ticks_min: int
    censored: bool


class MotionStep(BaseModel):
    """One instruction per original edge, including degenerate waypoints."""
    waypoint: int
    end: Vec3
    terrain: str
    action: Literal["approach","climb","jump_duck","crouch","descend","skip"]
    turn_deg: float
    caution: str | None = None
    mount_candidate: Vec3 | None = None
    projected_switch_tick: int | None = None
    projected_velocity: Vec3 | None = None


class Candidate(BaseModel):
    """Execution status for one route, separate from the prediction's accuracy."""

    via: str
    status: Literal["predicted", "engine_verified", "repeat_verified", "rejected"]
    reason: str | None = None
    constraints: list[str] = Field(default_factory=list)
    goal_point: Vec3 | None = None
    predicted_los_s: float | None = None
    predicted_arrival_s: float | None = None
    predicted_completion_s: float | None = None
    waypoints: list[Vec3] = Field(default_factory=list)
    controller_waypoints: list[Vec3] = Field(default_factory=list)
    predicted_ready_s: float | None = None
    first_loss_hu: int | None = None
    blocked_waypoint: int | None = None
    engine_attempts: int = 0
    engine_visible: int = 0
    engine_successes: int = 0
    repeatable: bool | None = None
    observed_los_s: float | None = None
    observed_threshold_s: float | None = None
    observed_shot_s: float | None = None
    observed_point: Vec3 | None = None
    point_error_hu: float | None = None
    trial_id: str | None = None
    equivalent_to: str | None = None
    selected: bool = False
    execution_trials: list[ExecutionTrial] = Field(default_factory=list)
    brake_trigger_hu: float | None = None
    proposed_steps: list[MotionStep] = Field(default_factory=list)
    projection_stop: Literal["terrain","budget","end"] | None = None


class EventRanges(BaseModel):
    """Closed [earliest, latest] seconds. Missing events have no interval."""
    los_s: tuple[float, float] | None = None
    threshold_s: tuple[float, float] | None = None
    shot_s: tuple[float, float] | None = None
    # Nonzero for an engineering tolerance, zero for raw repeat extrema.
    margin_s: float = 0.0
    crosses_budget: list[Literal["los", "threshold", "shot"]] = Field(default_factory=list)


class ContinuousForecast(BaseModel):
    """Independent command rollout. Shot time is a movement opportunity only."""
    model: str
    status: Literal["shot_window", "visible_only", "timeout", "stalled", "unsupported"]
    los_s: float | None = None
    threshold_s: float | None = None
    shot_s: float | None = None
    first_point: Vec3 | None = None
    shot_point: Vec3 | None = None
    last_waypoint: int
    ticks: int
    door_motion: bool = False
    planning: EventRanges | None = None


class TrialRepeatability(BaseModel):
    """Same-start evidence. Perturbations are counted separately."""
    los_span_ticks: int | None = None
    shot_span_ticks: int | None = None
    max_first_separation_hu: float | None = None
    max_shot_separation_hu: float | None = None
    observed: EventRanges | None = None
    with_perturbations: EventRanges | None = None
    within_tolerance: bool | None = None
    perturbations_tested: int = 0
    perturbations_passed: int = 0
    perturbations_within_tolerance: int = 0


class ExecutedRoute(BaseModel):
    """Private-server evidence per route and controller, never a theory label."""
    trial: str
    via: str
    waypoints: list[Vec3]
    controls: dict[str, Any]
    budget_ticks: int
    status: Literal["rejected","repeat_verified","engine_verified","inconclusive"]
    attempts: int
    successes: int
    los_s: float | None
    shot_s: float | None
    first_point: Vec3 | None
    shot_point: Vec3 | None
    predicted_los_s: float | None
    position_error_hu: float | None
    forecast: ContinuousForecast | None = None
    # Recorded before this trial. The latest solver may also be replayed
    # retrospectively, which must not rewrite that original prediction.
    prospective_forecast: ContinuousForecast | None = None
    threshold_s: float | None = None
    repeatability: TrialRepeatability | None = None
    perturbation_of: str | None = None
    near_fastest: bool = False
    equivalent_to: str | None = None
    selected: bool = False


class RouteCoverage(BaseModel):
    """Success per trial and repeatable cases on the same held-out inputs."""
    conditions: int
    passed: int
    attempts: int
    successes: int
    on_time: int
    on_time_passed: int
    missed: list[str]
    completion_by_case_s: dict[str, float] | None = None

    @model_validator(mode="after")
    def _check_condition_times(self):
        times = self.completion_by_case_s
        if times is not None and (
            self.conditions <= 0
            or len(times) != self.passed
            or len(self.missed) != len(set(self.missed))
            or self.passed + len(self.missed) != self.conditions
            or set(times).intersection(self.missed)
            or any(not key or not isfinite(t) or t <= 0 for key, t in times.items())
        ):
            raise ValueError("inconsistent repeatable condition times")
        return self

    def time_for_coverage(self, percent: int) -> float | None:
        """First real instant covering this share of ALL inputs, failures included."""
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError("coverage must be a whole percentage from 1 to 100")
        times = self.completion_by_case_s
        count = (self.conditions * percent + 99) // 100
        if times is None or count > len(times):
            return None
        return sorted(times.values())[count - 1]

    def repeatable_by(self, seconds: float) -> int | None:
        """How many complete, repeatable cases met the given inclusive deadline."""
        if not isfinite(seconds) or seconds < 0:
            raise ValueError("invalid deadline")
        if self.completion_by_case_s is None:
            return None
        return sum(t <= seconds for t in self.completion_by_case_s.values())


class RouteTiming(BaseModel):
    """Distribution among observed events. Error only compares jointly observed events."""
    observed: int
    earliest_s: float | None
    median_s: float | None
    p95_s: float | None
    worst_s: float | None
    paired: int
    mae_s: float | None
    p95_abs_error_s: float | None
    max_abs_error_s: float | None
    within_margin: int
    false_positives: int
    false_negatives: int


class BrakingEvidence(BaseModel):
    """Counterfactuals around a nominal approach, never part of the real sample count."""
    tested: int
    survived: int
    closed: int
    active_at_cutoff: int
    reason: Literal["supported", "untested", "lost_line", "budget_limited", "sensitive", "no_window"]
    rule_validated: bool
    conservative_shot_s: float | None


class RouteEvidence(BaseModel):
    """One executable plan with reference times distinct from perturbed observations."""
    via: str
    waypoints: list[Vec3]
    controls: dict[str, Any]
    forecast: ContinuousForecast
    screen: Literal["no_window", "fragile", "consistent", "untested"]
    braking: BrakingEvidence
    nominal_repeatable: bool
    nominal_observed_s: float | None
    nominal_shot_point: Vec3 | None
    validation: RouteCoverage
    by_axis: dict[str, RouteCoverage]
    first_los: RouteTiming
    ready: RouteTiming
    first_shot: RouteTiming
    failure_reasons: dict[str, int]


class RouteObjectives(BaseModel):
    """Selection on development data. A slower stability choice requires independent support."""
    theoretical_fastest: str | None
    actual_fastest: str | None
    stability_first: str | None
    theoretical_ties: list[str]
    actual_ties: list[str]
    stability_candidate: str | None
    stability_evidence: Literal["same_route", "replicated", "unconfirmed", "no_eligible_route"]


class RouteStudy(BaseModel):
    """Independent study. Never pool the trial counts across different input sets."""
    cohort: Literal["H", "T"]
    objectives: RouteObjectives
    candidates: dict[str, RouteEvidence]


class RouteComparison(RouteStudy):
    """Fixed-origin comparison for one build, weapon, goal and observation budget."""
    build: str
    origin: Vec3
    target: Vec3
    budget_ticks: int
    repeats: int
    planning_margin_s: float
    deadline_s: float
    original_objectives: RouteObjectives
    timing_study: RouteStudy | None = None


class EventTimes(BaseModel):
    """One route, one origin, seconds since start. Simulated shot means opportunity only."""

    arrival_s: float | None = None
    first_los_s: float | None = None
    speed_ready_s: float | None = None
    ready_s: float | None = None
    aim_complete_s: float | None = None
    shot_s: float | None = None


class Sightline(BaseModel):
    via: str
    first_los_s: float
    source: str
    trial: str | None = None
    point: Vec3 | None = None
    constraints: list[str] = Field(default_factory=list)
    waypoints: list[Vec3] = Field(default_factory=list)


class PerturbationSummary(BaseModel):
    """H cohort. Times condition on success. The denominator for coverage includes failures."""

    conditions: int
    repeatable: int
    attempts: int
    successes: int
    successful_mean_s: float | None = None
    successful_p50_s: float | None = None
    successful_p90_s: float | None = None
    time_for_90pct_s: float | None = None
    failures: dict[str, int]


class ServerObservation(EventTimes):
    source: Literal["phase9", "continuous", "contact", "window", "corridor"]
    trial: str
    via: str
    build: str
    attempts: int
    successes: int
    statistic: str
    budget_ticks: int | None = None
    controls: dict[str, Any] = Field(default_factory=dict)
    waypoints: list[Vec3] = Field(default_factory=list)
    shot_point: Vec3 | None = None
    settled_start: Vec3 | None = None
    prediction: EventTimes | None = None
    measured_minus_prediction: EventTimes | None = None
    perturbations: PerturbationSummary | None = None

    @model_validator(mode="after")
    def valid_reference(self):
        known = [v for v in (self.first_los_s, self.ready_s, self.shot_s) if v is not None]
        if (not self.attempts == self.successes >= 3 or self.shot_s is None
                or not all(isfinite(x) and x >= 0 for x in known) or known != sorted(known)):
            raise ValueError("Invalid repeated server event sequence")
        return self


class DeadlineResult(BaseModel):
    deadline_s: float
    event: str
    basis: Literal["server_reference", "simulation", "unavailable"]
    via: str | None = None
    trial: str | None = None
    time_s: float | None = None
    meets_deadline: bool | None = None
    slack_s: float | None = None
    repeatable_conditions_by_deadline: int | None = None
    conditions: int | None = None


class CalculationAnswer(BaseModel):
    """Public decision, separate from the legacy analytical controller on AtlasResult."""

    status: str
    confidence: Literal["repeated_server", "simulation_only", "unavailable"]
    build: str
    empirical_status: str
    analytical_via: str | None = None
    evidence: dict[str, dict[str, int]] = Field(default_factory=dict)
    model: EventTimes | None = None
    fastest_los: Sightline | None = None
    observation: ServerObservation | None = None
    deadline: DeadlineResult | None = None
    warnings: list[str] = Field(default_factory=list)
    jump_uncertainty: JumpUncertainty | None = None


class AtlasResult(BaseModel):
    """Complete Timing Atlas calculation result: theory min, empirical stats, and DAG breakdown."""

    answer: CalculationAnswer | None = None
    inputs: AtlasQuery | None = None
    map_name: str
    action: str
    goal_mode: str
    stop_mode: str
    weapon: str
    posture: str
    start_pos: Vec3
    start_callout: str
    end_pos: Vec3
    end_callout: str
    goal_point: Vec3
    already_has_los: bool
    path_distance_hu: float
    distance_to_goal_hu: float
    direct_distance_hu: float
    num_waypoints: int
    total_turn_deg: float
    elevation_gain_hu: float
    elevation_drop_hu: float
    num_ladders: int = 0
    num_jumps: int = 0
    num_drops: int = 0
    num_crouch_segments: int = 0
    status: str = "ok"
    route_via: str = "direct"
    first_los_s: float | None = None
    ready_to_fire_s: float | None = None
    candidate_count: int = 1
    candidates: list[Candidate] = Field(default_factory=list)
    executed_routes: list[ExecutedRoute] = Field(default_factory=list)
    route_comparison: RouteComparison | None = None
    fastest_repeat_via: str | None = None
    verified_alternative: ExecutionTrial | None = None
    visibility_state: str = "default"
    direct_route_s: float | None = None
    path_reachable: bool = True
    oriented_los_exposure: str = "occluded"
    oriented_los_in_fov: bool = False
    sightlines_lost_ratio: float
    knife_breakeven_hu: float
    # Headline timing metrics
    theoretical_min_s: float | None
    empirical_mean_s: float | None
    empirical_median_s: float | None
    empirical_p90_s: float | None
    empirical_std_s: float | None
    sum_subactions_s: float
    parallel_time_saved_s: float
    # Provenance & DAG breakdown
    calibration: CalibrationMatchInfo
    timeline: list[ActionNode]
    waypoints: list[Vec3] = Field(default_factory=list)
    calc_latency_ms: float = 0.0

"""V1 read model. Never replace a DAG time by a measurement from another controller."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from statistics import fmean, median

from .evidence import BUILD, fingerprint
from .jump_uncertainty import jump_uncertainty
from .param_bank import SUFFICIENT_N
from .robustness import quantile
from .schema import (
    AtlasResult,
    CalculationAnswer,
    DeadlineResult,
    EventTimes,
    PerturbationSummary,
    ServerObservation,
    Sightline,
)
from .trajectory import _load


def _predicted(forecast):
    if forecast is None:
        return None
    return EventTimes(first_los_s=forecast.los_s, ready_s=forecast.threshold_s, shot_s=forecast.shot_s)


def _repeated_routes(r: AtlasResult):
    """Each item must stand on its own. No pooled times, votes or borrowed controls."""
    book = r.route_comparison
    key = fingerprint(r.map_name, [r.start_pos], r.end_pos, r.visibility_state)
    fixed = (
        (_load(Path(__file__).with_name("fixed_events.json"), key) or {}) if book or r.executed_routes else {}
    )
    if book:
        for tag, candidate in book.candidates.items():
            if not candidate.nominal_repeatable:
                continue
            records = fixed.get(tag, [])
            if (
                len(records) != book.repeats
                or not all(row["success"] for row in records)
                or median(row["shot_s"] for row in records) != candidate.nominal_observed_s
            ):
                raise ValueError(f"Missing or mismatched fixed-start record {tag}")
            yield ServerObservation(
                source="phase9",
                build=book.build,
                via=candidate.via,
                trial=tag,
                attempts=book.repeats,
                successes=book.repeats,
                statistic="nominal_medians",
                first_los_s=median(row["first_los_s"] for row in records),
                ready_s=median(row["ready_s"] for row in records),
                shot_s=candidate.nominal_observed_s,
                shot_point=candidate.nominal_shot_point,
                settled_start=tuple(records[0]["actual_start"]),
                budget_ticks=book.budget_ticks,
                controls=candidate.controls,
                waypoints=candidate.waypoints,
                prediction=_predicted(candidate.forecast),
            )
    for item in r.executed_routes:
        if (
            item.perturbation_of
            or item.equivalent_to
            or item.status != "repeat_verified"
            or item.shot_s is None
            or not item.attempts == item.successes >= 3
        ):
            continue
        ref = fixed.get(item.trial, [])
        ready = item.threshold_s
        if (
            ready is None
            and ref
            and len(ref) == item.attempts
            and all(x["success"] for x in ref)
            and median(x["shot_s"] for x in ref) == item.shot_s
            and median(x["first_los_s"] for x in ref) == item.los_s
        ):
            ready = median(x["ready_s"] for x in ref)
        yield ServerObservation(
            source="continuous" if item.forecast else "contact",
            build=BUILD,
            via=item.via,
            trial=item.trial,
            attempts=item.attempts,
            successes=item.successes,
            statistic="archived_reference",
            first_los_s=item.los_s,
            ready_s=ready,
            shot_s=item.shot_s,
            shot_point=item.shot_point,
            controls=item.controls,
            waypoints=item.waypoints,
            budget_ticks=item.budget_ticks,
            prediction=_predicted(item.forecast),
        )
    for item in r.candidates:
        for trial in item.execution_trials:
            if (
                trial.eligible
                and trial.repeatable
                and trial.shot_s is not None
                and trial.successes == trial.clean == trial.attempts >= 3
            ):
                yield ServerObservation(
                    source="window",
                    build=BUILD,
                    via=trial.via,
                    trial=trial.id,
                    attempts=trial.attempts,
                    successes=trial.successes,
                    statistic="archived_reference",
                    first_los_s=trial.first_los_s,
                    ready_s=trial.threshold_s,
                    shot_s=trial.shot_s,
                    shot_point=trial.shot_point,
                    controls=trial.controls,
                    waypoints=item.controller_waypoints,
                )
        if (
            item.status == "repeat_verified"
            and item.trial_id
            and item.observed_shot_s is not None
            and item.engine_successes == item.engine_attempts >= 3
        ):
            # Older summaries give a shot under their own controller. Only geometric LOS
            # has the same event definition as the analytical DAG.
            yield ServerObservation(
                source="corridor",
                build=BUILD,
                via=item.via,
                trial=item.trial_id,
                attempts=item.engine_attempts,
                successes=item.engine_successes,
                statistic="archived_reference",
                first_los_s=item.observed_los_s,
                ready_s=item.observed_threshold_s,
                shot_s=item.observed_shot_s,
                waypoints=item.controller_waypoints,
                prediction=EventTimes(first_los_s=item.predicted_los_s)
                if item.predicted_los_s is not None
                else None,
            )


def _held_out(r, tag):
    from .route_cases import measured_case

    item = r.route_comparison.candidates[tag]
    validation = item.validation
    rows = [
        a for i in range(validation.conditions) for a in measured_case(r, f"H{i:02d}").outcomes[tag].attempts
    ]
    times = sorted(a.discharge_s for a in rows if a.strict)
    if len(rows) != validation.attempts or len(times) != validation.successes:
        raise ValueError("Archived shot counts disagree with the validation table")
    enough = validation.passed >= SUFFICIENT_N
    return PerturbationSummary(
        conditions=validation.conditions,
        repeatable=validation.passed,
        attempts=validation.attempts,
        successes=len(times),
        failures=item.failure_reasons,
        successful_mean_s=fmean(times) if enough else None,
        successful_p50_s=median(times) if enough else None,
        successful_p90_s=quantile(times, 0.9) if enough else None,
        time_for_90pct_s=validation.time_for_coverage(90),
    )


def _analytical(r):
    if r.status != "ok":
        return None
    nodes = {n.node_id: n for n in r.timeline}
    arrival = None
    if r.goal_mode == "arrive_point" and r.action != "hold_angle":
        arrival = next(c.predicted_arrival_s for c in r.candidates if c.selected)
    speed = None
    ready = None
    shot = None
    if r.ready_to_fire_s is not None:
        speed = nodes["decel_stop"].end_s if "decel_stop" in nodes else (arrival or r.first_los_s or 0.0)
        # Match the server's threshold event. Aiming may finish later and can
        # overlap the six-command hold, but the weapon cannot be on cooldown.
        ready = max(
            [speed] + [n.end_s for n in r.timeline if n.node_id in ("weapon_ready_init", "deploy_primary")]
        )
        if r.goal_mode == "first_los":
            # Conditional opportunity, not a discharge. For the fixed AK protocol
            # wait six ready commands before the trigger command, overlapping aim.
            shot = r.ready_to_fire_s
            if r.weapon == "ak47":
                shot = max(shot, ready + 6 / 64)
    return EventTimes(
        arrival_s=arrival,
        first_los_s=r.first_los_s,
        speed_ready_s=speed,
        ready_s=ready,
        aim_complete_s=r.ready_to_fire_s,
        shot_s=shot,
    )


def _sightlines(r, records):
    for c in r.candidates:
        if c.status == "rejected" or c.predicted_los_s is None or c.equivalent_to:
            continue
        yield Sightline(
            via=c.via,
            first_los_s=c.predicted_los_s,
            source="dag",
            point=c.goal_point,
            constraints=c.constraints,
            waypoints=c.waypoints,
        )
    for ref in records:
        if ref.prediction and ref.prediction.first_los_s is not None and ref.source != "corridor":
            yield Sightline(
                via=ref.via,
                first_los_s=ref.prediction.first_los_s,
                source=ref.source,
                trial=ref.trial,
                waypoints=ref.waypoints,
            )


def _deadline(r, answer, records):
    q = r.inputs
    if q.deadline_s is None:
        return None
    event = q.deadline_event
    if event == "auto":
        if q.goal_mode == "arrive_point" and q.action != "hold_angle":
            event = "arrival"
        elif q.stop_mode == "none" or q.weapon == "knife":
            event = "first_los"
        else:
            event = "shot"
    field = event + "_s"
    result = DeadlineResult(deadline_s=q.deadline_s, event=event, basis="unavailable")
    # When a reference exists, compare the same controller and event. Never
    # replace an absent measured event by another route's simulated value.
    ref = answer.observation
    if event == "first_los" and ref:
        ref = min((x for x in records if x.first_los_s is not None), key=lambda x: x.first_los_s, default=ref)
    if ref:
        t = getattr(ref, field)
        result.via, result.trial = ref.via, ref.trial
        if t is not None:
            result.basis = "server_reference"
        if ref.source == "phase9" and event == "shot":
            check = r.route_comparison.candidates[ref.trial].validation
            result.repeatable_conditions_by_deadline = check.repeatable_by(q.deadline_s)
            result.conditions = check.conditions
    elif event == "first_los" and answer.fastest_los:
        t = answer.fastest_los.first_los_s
        result.via = answer.fastest_los.via
        result.basis = "simulation"
    else:
        t = getattr(answer.model, field) if answer.model else None
        if t is not None:
            result.via = r.route_via
            result.basis = "simulation"
    if t is not None:
        result.time_s = t
        result.meets_deadline = t <= q.deadline_s
        result.slack_s = round(q.deadline_s - t, 9)
    return result


def _evidence_counts(r):
    # Count unique controllers per archive, not trials. Some archives share
    # controls and their totals must not be used as independent sample sizes.
    sources = {
        "corridor": {c.trial_id: c.status for c in r.candidates if c.trial_id},
        "window": {
            t.id: "repeat_verified"
            if t.eligible and t.repeatable
            else ("inconclusive" if t.successes else "rejected")
            for c in r.candidates
            for t in c.execution_trials
        },
        "motion": {
            x.trial: x.status for x in r.executed_routes if not x.perturbation_of and not x.equivalent_to
        },
    }
    if r.route_comparison:
        sources["phase9"] = {
            k: "repeat_verified" if x.nominal_repeatable else "not_repeatable"
            for k, x in r.route_comparison.candidates.items()
        }
    return {name: dict(Counter(trials.values())) for name, trials in sources.items() if trials}


def summarize(r: AtlasResult, empirical_status: str, *, snapped=False, full_reload=False):
    records = list(_repeated_routes(r))
    # Select fixed controls only. Holdout outcomes never affect the ranking.
    ref = min(records, key=lambda a: a.shot_s, default=None)
    if ref and ref.source == "phase9":
        ref.perturbations = _held_out(r, ref.trial)
    if ref and ref.prediction:
        ref.measured_minus_prediction = EventTimes(
            **{
                field: round(getattr(ref, field) - v, 8)
                for field, v in ref.prediction.model_dump().items()
                if v is not None and getattr(ref, field) is not None
            }
        )
    model = _analytical(r)
    status = r.status
    if ref:
        status = "measured_alternative" if model is None else "measured"
    elif model:
        status = "estimated"
    answer = CalculationAnswer(
        status=status,
        build=BUILD,
        empirical_status=empirical_status,
        analytical_via=r.route_via if model else None,
        evidence=_evidence_counts(r),
        confidence="repeated_server" if ref else ("simulation_only" if model else "unavailable"),
        model=model,
        observation=ref,
        fastest_los=min(_sightlines(r, records), key=lambda x: x.first_los_s, default=None),
    )
    if ref:
        if ref.source == "corridor":
            answer.warnings.append("legacy_controller_protocol")
        if ref.perturbations and ref.perturbations.repeatable < ref.perturbations.conditions:
            answer.warnings.append("failed_perturbations")
    if not ref and answer.evidence:
        answer.warnings.append("no_repeatable_server_reference")
    if snapped:
        answer.warnings.append("coordinates_snapped")
    if full_reload:
        answer.warnings.append("assumed_full_reload")
    if r.inputs.vel != (0.0, 0.0, 0.0):
        answer.warnings.append("initial_velocity_projected_along_first_segment")
    if r.posture == "crouch" and any(n.node_id.startswith("move_") for n in r.timeline):
        answer.warnings.append("stands_before_moving")
    if model and model.shot_s is not None:
        answer.warnings.append("shot_requires_continued_visibility_and_ground_contact")
    for candidate in r.candidates:
        if candidate.selected:
            answer.warnings.extend(candidate.constraints)
    answer.deadline = _deadline(r, answer, records)
    if model:
        answer.jump_uncertainty = jump_uncertainty(r)
    return answer

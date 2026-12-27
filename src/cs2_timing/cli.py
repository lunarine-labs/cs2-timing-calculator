"""Console commands for CS2 Timing Calculator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table


app = typer.Typer(name="cs2timing", help="CS2 Timing Calculator")
calculator_app = typer.Typer(name="cs2calc", add_completion=False, pretty_exceptions_enable=False)
console = Console()


@app.command("atlas-callouts")
def cmd_atlas_callouts(
    map_name: str = typer.Option("de_mirage", "--map", help="CS2 competitive map name"),
) -> None:
    """List navigable callout names and representative 3D coordinates for a CS2 map."""
    from cs2_timing.atlas import list_map_callouts

    items = list_map_callouts(map_name)
    tbl = Table(title=f"Timing Atlas Navigable Callouts — {map_name} ({len(items)} zones)")
    tbl.add_column("Callout")
    tbl.add_column("Nav Areas", justify="right")
    tbl.add_column("Representative (x, y, z)", justify="right")
    for it in items:
        p = it["pos"]
        tbl.add_row(str(it["callout"]), str(it["num_nav_areas"]), f"{p[0]:.0f}, {p[1]:.0f}, {p[2]:.0f}")
    console.print(tbl)


def _print_route_study(study) -> None:
    roles = study.objectives
    data = study.candidates
    console.print(f"Independent input set {study.cohort}, {len(data)} candidates")
    for title, tag in (
        ("Theoretical fastest", roles.theoretical_fastest),
        ("Measured fastest", roles.actual_fastest),
        ("Stability first", roles.stability_first),
    ):
        if tag is None:
            console.print(f"{title} unavailable")
            continue
        subject = data[tag]
        if title == "Theoretical fastest":
            console.print(f"{title} {', '.join(roles.theoretical_ties)}, simulated opportunity "
                          f"{subject.forecast.shot_s:.3f}s")
        else:
            choice = ', '.join(roles.actual_ties) if title == "Measured fastest" else tag
            console.print(f"{title} {choice}, nominal server shot {subject.nominal_observed_s:.3f}s")
    if roles.stability_evidence == "same_route":
        console.print("Both measured objectives chose the same plan. No separate stability advantage claimed.")
    elif roles.stability_evidence == "unconfirmed":
        console.print("The slower candidate did not reproduce its advantage on unseen inputs.")
    for tag, plan in sorted(data.items()):
        h = plan.validation
        shot = plan.first_shot
        origin = plan.by_axis["origin"]
        measured = f"{shot.median_s:.3f}/{shot.p95_s:.3f}s" if shot.observed else "no verified shot"
        console.print(f"{tag}  shots {h.successes}/{h.attempts}, repeatable {h.passed}/{h.conditions}, "
                      f"start offsets {origin.passed}/{origin.conditions}, on time {h.on_time}/{h.attempts}, "
                      f"P50/P95 among successes {measured}", markup=False)
        if h.completion_by_case_s is not None:
            t90 = h.time_for_coverage(90)
            shown = f"by {t90:.3f}s" if t90 is not None else "not reached"
            console.print(f"  90% repeatable coverage {shown}. "
                          f"Repeatable and on time in {h.on_time_passed}/{h.conditions} conditions.",
                          markup=False)
        if shot.within_margin < shot.paired:
            console.print(f"  Shot timing outside the planning margin in "
                          f"{shot.paired - shot.within_margin}/{shot.paired} paired shots, "
                          f"worst error {shot.max_abs_error_s:.3f}s.", markup=False)
        if plan.braking.reason != "supported":
            caution = "Excluded from conservative window" if (
                plan.braking.rule_validated and plan.braking.reason == "lost_line"
            ) else "Window diagnostic"
            console.print(f"  {caution} {plan.braking.reason}, "
                          f"{plan.braking.survived}/{plan.braking.tested} simulated offsets kept the shot.", markup=False)


def _print_motion_evidence(result) -> None:
    """Show fixed-input measurements separately from the analytical plan."""
    experiment = result.route_comparison
    if experiment:
        console.print(f"Paired CS2 routes, build {experiment.build}, {experiment.budget_ticks / 64:.3f}s budget, "
                      f"on-time target {experiment.deadline_s}s")
        _print_route_study(experiment)
        old = experiment.original_objectives
        stable = old.stability_first or f"{old.stability_candidate} unconfirmed"
        console.print(f"Original three routes only | predicted {', '.join(old.theoretical_ties)} | "
                      f"measured {', '.join(old.actual_ties)} | stability {stable}", markup=False)
        if experiment.timing_study:
            _print_route_study(experiment.timing_study)
        console.print(f"P50 and P95 use verified shots only. Each condition has {experiment.repeats} repeats.")
    rows = result.executed_routes
    if experiment and not rows:
        return
    if experiment:
        console.print("Earlier controller trials, separate candidate pool")
    selected = next((item for item in rows if item.selected), None)
    if not selected:
        console.print("No repeat-verified movement for this exact query." if rows
                      else "No archived movement trials for this exact query.")
        return

    def interval(bounds) -> str:
        if bounds is None:
            return "-"
        a, b = bounds
        return f"{a:.3f}s" if a == b else f"{a:.3f}-{b:.3f}s"

    span = selected.repeatability
    console.print(f"CS2 local server | {selected.trial} via {selected.via} | "
                  f"{selected.successes}/{selected.attempts} verified shots", markup=False)
    if span and span.observed:
        measured = span.observed
        console.print(f"Observed LOS {interval(measured.los_s)} | ready {interval(measured.threshold_s)} | "
                      f"shot {interval(measured.shot_s)}")
        if span.perturbations_tested:
            console.print(f"Offsets within tolerance {span.perturbations_within_tolerance}/{span.perturbations_tested}")
        if span.with_perturbations:
            pooled = span.with_perturbations
            console.print(f"Across tested starts and inputs | LOS {interval(pooled.los_s)} | "
                          f"ready {interval(pooled.threshold_s)} | shot {interval(pooled.shot_s)}")
    else:
        console.print(f"Observed LOS {selected.los_s:.3f}s | shot {selected.shot_s:.3f}s")
    if selected.forecast and selected.forecast.planning:
        estimate = selected.forecast.planning
        console.print(f"{selected.forecast.model} planning range (+/-{estimate.margin_s:.2f}s) | "
                      f"LOS {interval(estimate.los_s)} | ready {interval(estimate.threshold_s)} | "
                      f"shot {interval(estimate.shot_s)}")
        if estimate.crosses_budget:
            console.print(f"Range extends beyond the {selected.budget_ticks/64:.3f}s budget "
                          f"for {', '.join(estimate.crosses_budget)}.")
    console.print(f"{sum(r.near_fastest and not r.equivalent_to for r in rows)} close route(s) | "
                  f"{sum(r.status == 'rejected' and not r.perturbation_of for r in rows)} rejected")


def _print_measured_study(study) -> None:
    def seconds(t):
        return "-" if t is None else f"{t:.3f}s"

    console.print(f"Study {study.cohort}, {study.map_name}, CS2 build {study.build}. "
                  f"Budget {study.budget_ticks / 64}s, on-time target {study.deadline_s}s.", markup=False)
    console.print("P50/P95/worst use strict shots. Coverage and repeatability count all tested conditions.")
    if study.cohort in ("H", "K"):
        console.print("The conservative screen was evaluated retrospectively here.")
    if study.query_roles:
        labels = ", ".join(f"{name} {tag or 'unavailable'}" for name, tag in study.query_roles.items())
        console.print(f"Roles before server trials: {labels}", markup=False)
    for tag, row in study.candidates.items():
        h = row.validation
        console.print(f"{tag}  shots {h.successes}/{h.attempts}, repeatable {h.passed}/{h.conditions}, "
                      f"repeatable by target {h.on_time_passed}/{h.conditions}", markup=False)
        t90 = seconds(row.time_for_90pct_s) if row.time_for_90pct_s else "not reached"
        console.print(f"  P50/P95/worst {seconds(row.median_s)} / {seconds(row.p95_s)} / "
                      f"{seconds(row.worst_s)}, 90% coverage {t90}")
        split = ", ".join(f"{key} {part.passed}/{part.conditions}" for key, part in row.by_axis.items())
        console.print(f"  Repeatable by input: {split}", markup=False)
        console.print(f"  Shot FP/FN raw {row.raw_fp}/{row.raw_fn}, "
                      f"conservative {row.conservative_fp}/{row.conservative_fn}")
        if row.brake_sweeps:
            bands = []
            for s in row.brake_sweeps:
                last = s.last_consecutive_tick
                bands.append(f"{s.codes[0]}-{s.codes[-1]} {s.pattern} ({'none' if last is None else last})")
            console.print("  Brake delay 0..5, 1 = repeatable (last consecutive tick): " + ", ".join(bands),
                          markup=False)
        if h.missed:
            missed = f"all {h.conditions} inputs" if h.passed == 0 else ", ".join(h.missed)
            console.print(f"  Not repeatable: {missed}", markup=False)


def _print_route_case(sample) -> None:
    def seconds(t):
        return "-" if t is None else f"{t:.3f}s"

    def difference(forecast, attempt):
        if forecast is None:
            return "FN" if attempt.strict else "-"
        if not attempt.strict:
            return "FP"
        delta = (forecast - attempt.discharge_s) * 1000
        return f"{delta:+.3f}".rstrip("0").rstrip(".") if delta else "0"

    def sequence(outcome, key):
        events = [getattr(a, key) for a in outcome.attempts]
        return " / ".join("-" if v is None else f"{v:.3f}" for v in events)

    console.print(f"{sample.code}  {sample.map_name}  {sample.condition}  CS2 build {sample.build}", markup=False)
    console.print(f"Start offset {sample.offset_xy} hu, velocity {sample.velocity} hu/s, "
                  f"yaw {sample.yaw_deg:g} deg for {sample.heading_ticks} commands, "
                  f"crouch {sample.crouch_ticks}, brake delay {sample.brake_lag_ticks}", markup=False)
    console.print(f"Budget {sample.budget_ticks / 64:g}s. Server times in seconds, repeats 0 / 1 / 2.")
    console.print("Shot error is raw forecast minus strict server shot. FP = forecast only, "
                  "FN = server only, - = no event.")
    if sample.cohort in ("H", "K"):
        console.print("The conservative screen was evaluated retrospectively here.")
    if sample.query_roles:
        roles = ", ".join(f"{name} {tag or 'unavailable'}" for name, tag in sample.query_roles.items())
        console.print(f"Command benchmark, {roles}", markup=False)
    for tag, v in sample.outcomes.items():
        passed = sum(a.strict for a in v.attempts)
        label = "repeatable" if v.repeatable else "not repeatable"
        console.print(f"{tag}  verified {passed}/3, {label}", markup=False)
        console.print(f"  Predicted LOS {seconds(v.predicted_los_s)}, ready {seconds(v.predicted_ready_s)}, "
                      f"shot {seconds(v.predicted_shot_s)}", markup=False)
        console.print(f"  Conservative shot {seconds(v.conservative_shot_s)}, {v.window}, "
                      f"{v.offsets_survived}/{v.offsets_tested} simulated offsets kept a shot", markup=False)
        console.print(f"  LOS {sequence(v, 'los_s')} | ready {sequence(v, 'ready_s')}", markup=False)
        spans = " / ".join(str(a.longest_visible_ticks) for a in v.attempts)
        errors = " / ".join(difference(v.predicted_shot_s, a) for a in v.attempts)
        console.print(f"  Discharge {sequence(v, 'discharge_s')} | Longest LOS (ticks) {spans}", markup=False)
        console.print(f"  Shot error (ms) {errors}", markup=False)
        missed = [f"rep {a.rep} {a.reason}" for a in v.attempts if not a.strict]
        if missed:
            console.print("  " + ", ".join(missed), markup=False)


@calculator_app.command()
@app.command("atlas-calc")
def cmd_atlas_calc(
    map_name: str = typer.Option("de_mirage", "--map", help="CS2 map (e.g. de_mirage, de_inferno, de_nuke)"),
    start: str = typer.Option("PalaceInterior", help="Start callout name OR 'x,y,z' Hammer coordinates"),
    end: str = typer.Option("Connector", help="End callout name OR 'x,y,z' Hammer coordinates"),
    yaw: float = typer.Option(0.0, help="Initial player facing yaw in degrees [-180, 180]"),
    pitch: float = typer.Option(0.0, help="Vertical view direction in degrees"),
    vel: str = typer.Option("0,0,0", help="Initial player velocity 'vx,vy,vz' in hu/s"),
    weapon: str = typer.Option("ak47", help="Active weapon (ak47, m4a1_silencer, awp, knife, etc.)"),
    posture: str = typer.Option("stand", help="Initial posture: stand | walk | crouch | scoped"),
    action: str = typer.Option(
        "rifle_move",
        help="Action plan: rifle_move | knife_switch_move | shift_walk_move | flash_support | hold_angle",
    ),
    route_mode: str = typer.Option("fastest_los", help="Search alternate sightlines or use direct"),
    target_crouching: bool = typer.Option(False, help="Target is crouching"),
    preserve_coordinates: bool = typer.Option(True, help="Keep measured foot coordinates. Disable for legacy snapping"),
    visibility_state: str = typer.Option("default", help="default | mesh_only | connector_open (Overpass)"),
    has_flash: bool = typer.Option(True, help="Flash available in inventory"),
    goal_mode: str = typer.Option("first_los", help="Goal condition: first_los (first 3D sightline) | arrive_point"),
    stop_mode: str = typer.Option("counter_strafe", help="Stopping mode: counter_strafe | natural_release | none"),
    source: str = typer.Option("auto", help="Empirical source: auto | pro_match | real_cs2_bot | human_calib"),
    is_reloading: bool = typer.Option(False, help="Is player currently reloading at t0?"),
    reload_remaining_s: float = typer.Option(0.0, help="Remaining reload time (s) if reloading"),
    weapon_deploy_remaining_s: float = typer.Option(0.0, help="Remaining weapon draw time in seconds"),
    flash_blind_remaining_s: float = typer.Option(0.0, help="Remaining blindness in seconds"),
    deadline_s: float | None = typer.Option(None, "--deadline", "--deadline-s", help="Inclusive deadline, in seconds since start"),
    deadline_event: str = typer.Option("auto", help="auto | arrival | first_los | ready | shot"),
    compare: bool = typer.Option(False, help="Compare rifle_move, knife_switch_move, shift_walk_move & flash_support"),
    bank_dir: Path | None = typer.Option(None, help="Override the bundled Timing Atlas parameter bank"),
    list_callouts: bool = typer.Option(False, "--list-callouts", help="Show valid named locations and exit"),
    version: bool = typer.Option(False, "--version", help="Print calculator version and exit"),
    json_out: bool = typer.Option(False, help="Emit machine-readable JSON output"),
    include_motion: bool = typer.Option(False, "--include-motion", help="Show archived CS2 trials and continuous planning ranges"),
    route_study: str | None = typer.Option(None, "--route-study", help="Compare one archived input set: H, K, L, T, U or Q"),
    route_case: str | None = typer.Option(None, "--route-case", help="Show one archived input, e.g. H42, and all measured attempts"),
) -> None:
    """CS2 Timing Calculator. Offline movement, first sightline, readiness and recorded shots."""
    from cs2_timing import __version__
    from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator
    from cs2_timing.atlas.inputs import OutOfScope
    from cs2_timing.atlas.presentation import print_answer

    # Redirected Windows streams otherwise inherit a legacy system code page.
    if sys.platform == "win32" and sys.stdout is sys.__stdout__ and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if version:
        typer.echo(__version__)
        return

    try:
        if list_callouts:
            from cs2_timing.atlas import list_map_callouts
            from cs2_timing.atlas.inputs import normalize

            level = normalize(AtlasQuery(map_name=map_name)).map_name
            if json_out:
                typer.echo(json.dumps(list_map_callouts(level), ensure_ascii=False, allow_nan=False))
            else:
                cmd_atlas_callouts(level)
            return
        if route_case is not None and route_study is not None:
            raise ValueError("Choose either --route-case or --route-study")
        use_records = route_case is not None or route_study is not None
        if use_records and (compare or deadline_s is not None):
            raise ValueError("Archived inputs require one action and their original time limit")
        q = AtlasQuery(
            map_name=map_name, start=start, end=end, yaw=yaw, pitch=pitch,
            vel=tuple(map(float, vel.split(","))), weapon=weapon, posture=posture,
            is_reloading=is_reloading, reload_remaining_s=reload_remaining_s,
            weapon_deploy_remaining_s=weapon_deploy_remaining_s,
            flash_blind_remaining_s=flash_blind_remaining_s,
            action=action, goal_mode=goal_mode, route_mode=route_mode,
            target_crouching=target_crouching, has_flash=has_flash, visibility_state=visibility_state,
            preserve_coordinates=preserve_coordinates, stop_mode=stop_mode,
            deadline_s=deadline_s, deadline_event=deadline_event,
            include_motion=include_motion or use_records, source_preference=source,
        )
        calc = TimingAtlasCalculator(bank_dir=bank_dir)
        results = calc.compare_actions(q) if compare else [calc.calculate(q)]
        res = results[0]
        if use_records:
            from cs2_timing.atlas.route_cases import measured_case, measured_study

            sample = measured_case(res, route_case) if route_case is not None else measured_study(res, route_study)
            if json_out:
                typer.echo(sample.model_dump_json())
            elif route_case is not None:
                _print_route_case(sample)
            else:
                _print_measured_study(sample)
            return
    except (ValueError, FileNotFoundError) as exc:
        status = ("out_of_scope" if isinstance(exc, OutOfScope) else
                  "missing_assets" if isinstance(exc, FileNotFoundError) else "invalid_input")
        if json_out:
            typer.echo(json.dumps({"status": status, "reason": str(exc)}, ensure_ascii=False))
        else:
            typer.echo(f"{status}  {exc}", err=True)
        raise typer.Exit(2) from exc
    if json_out:
        data = [r.model_dump(mode="json") for r in results]
        typer.echo(json.dumps(data if compare else data[0], ensure_ascii=False, allow_nan=False))
        return
    if include_motion:
        _print_motion_evidence(res)
        console.print("Analytical plan")
    for row in results:
        print_answer(console, row, brief=compare)
        if compare:
            console.print()

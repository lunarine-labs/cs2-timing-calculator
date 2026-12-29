"""Compact terminal view of the same V1 answer serialized by the JSON CLI."""

from __future__ import annotations

from rich.table import Table

from .jump_uncertainty import FallBand, JumpUncertainty
from .schema import AtlasResult


def seconds(t):
    return "—" if t is None else f"{t:.3f}s"


SUPPORT = {
    "coarse_only": "只有跨地图或宽类别样本",
    "insufficient_data": "没有足够的匹配样本",
    "not_applicable": "本次没有可校准的移动段",
    "outside_sample_range": "超出经验样本的距离或时间范围",
    "mean_only": "小样本，仅提供均值估算",
    "modelled_distribution": "同图同类移动估算，非该路线复测分布",
}
STATUS = {
    "ok": "模拟预测",
    "no_los": "当前位置或已搜索路径没有可用枪线",
    "no_executable_candidate": "原控制器没有通过的候选",
    "unreachable": "导航未找到可达路径",
    "no_flash": "没有闪光弹",
    "unverified_throw": "仅估计引爆时间，未验证轨迹或效果",
}
EVENT = {"arrival": "到点", "first_los": "首见", "ready": "就绪", "shot": "首枪"}
WARN = {
    "coordinates_snapped": "坐标已吸附至导航区中心",
    "stands_before_moving": "从蹲姿起身后移动",
    "assumed_full_reload": "换弹按完整时长计算",
    "legacy_controller_protocol": "早期控制器的扣弹记录，未套用后续连续就绪标准",
    "failed_perturbations": "部分扰动条件未通过",
    "no_repeatable_server_reference": "没有满足重复标准的同条件实测",
    "initial_velocity_projected_along_first_segment": "初速按第一段方向投影",
    "shot_requires_continued_visibility_and_ground_contact": "开枪机会以持续通视、低速和接地为前提",
    "short_los_window": "短暂可见，制动可能丢失枪线",
    "unconfirmed_vertical_link": "垂直通道未确认",
    "unconfirmed_step": "台阶未确认",
    "previously_blocked_approach": "同一接近方向曾受阻",
    "drop_down": "落差",
    "ladder_climb": "梯子",
    "sharp_turn": "急转",
    "jump_up": "跳跃",
    "crouch_tunnel": "低矮通道",
}


def _jump_reference(console, u: JumpUncertainty, brief: bool):
    console.print("[bold]可能误差 · 若落地后再跳[/]  仅供参考，未计入总时间和截止判断")
    timing = u.timing
    if timing:
        console.print(
            f"Mirage 专服 · AK-47 站姿持续前进 · {timing.conditions} 种再跳时机 × {timing.repeats} 次"
        )
        # Match JS toFixed(1) for the 31.25 ms tie at 16 hu.
        spans = "  ".join(
            f"{c.distance_hu} hu  0–{int(c.extra_s[1] * 10000 + 0.5) / 10:.1f} ms"
            for c in timing.crossings
        )
        console.print("从同一落点起算，相对各距离最快样本的额外耗时（不可累加）  " + spans)
    else:
        console.print("当前装备或移动方式缺少对应的再跳耗时样本。")
    if brief:
        return
    s = u.study
    console.print(
        f"zer0k-z 平地实验 · 水平速度 {s.horizontal_hu_s} hu/s · 比例取各采样点实测范围"
    )
    for label, setting, bands in (
        ("落速 (hu/s)", f"输入间隔 {s.fixed_gap_ms:g} ms，每档 {s.n_per_fall} 次", s.by_fall_hu_s),
        ("跳跃输入间隔 (ms)", f"落速约 {s.approx_fall_hu_s} hu/s，每档 {s.n_per_gap} 次", s.by_gap_ms),
    ):
        table = Table(label, "完美连跳", "保速（含恢复）", title=setting)
        if isinstance(bands[0], FallBand):
            table.add_column("末段 2 hu 理论用时")
        for b in bands:
            cells = [
                " / ".join(f"{v:g}" for v in b.points),
                "–".join(f"{p:.1f}" for p in b.perfect_pct) + "%",
                "–".join(f"{p:.1f}" for p in b.retained_pct) + "%",
            ]
            if isinstance(b, FallBand):
                cells.append("–".join(f"{t:.1f}" for t in b.last_two_hu_ms) + " ms")
            table.add_row(*cells)
        console.print(table)
    console.print("末段用时表示落地前最后 2 hu 需要多久，不代表额外延迟。")
    console.print("恢复水平速度仍可能损失跳高。保速率无法换算为本路线的成功率或时间误差。")


def print_answer(console, r: AtlasResult, *, brief=False):
    a = r.answer
    obs, model, best = a.observation, a.model, a.fastest_los
    console.print(
        f"[bold]{r.map_name}  {r.start_callout} → {r.end_callout}[/]  {r.weapon}  {r.posture}  {r.action}"
    )
    if obs:
        console.print(
            f"[bold green]专服复测[/]  {obs.via} · {obs.trial}  {obs.successes}/{obs.attempts}  "
            f"Build {obs.build}  {obs.source}"
        )
        console.print(
            f"首见 {seconds(obs.first_los_s)}  首次就绪 {seconds(obs.ready_s)}  "
            f"实际首枪 {seconds(obs.shot_s)}（扣弹，未测命中）"
        )
        if obs.prediction:
            p = obs.prediction
            console.print(
                f"同路线预测  首见 {seconds(p.first_los_s)}  就绪 {seconds(p.ready_s)}  "
                f"首枪机会 {seconds(p.shot_s)}"
            )
            delta = obs.measured_minus_prediction
            errors = [
                f"{EVENT[k]} {v * 1000:+.1f}ms"
                for k, v in (
                    ("first_los", delta.first_los_s),
                    ("ready", delta.ready_s),
                    ("shot", delta.shot_s),
                )
                if v is not None
            ]
            if errors:
                console.print("实测减预测  " + "  ".join(errors))
        if obs.perturbations:
            h = obs.perturbations
            console.print(
                f"独立扰动组  首枪 {h.successes}/{h.attempts}  重复通过 {h.repeatable}/{h.conditions}  "
                f"九成条件完成时间 {seconds(h.time_for_90pct_s) if h.time_for_90pct_s else '未达到'}"
            )
            if h.successful_mean_s is not None:
                console.print(
                    f"仅成功试次  均值 {seconds(h.successful_mean_s)}  P50 {seconds(h.successful_p50_s)}  "
                    f"P90 {seconds(h.successful_p90_s)}"
                )
    elif model:
        console.print("[yellow]仅模拟预测，缺少同条件重复实测。[/]")
    if a.evidence and not brief:
        states = {
            "repeat_verified": "复测通过",
            "engine_verified": "单组有成功",
            "rejected": "拒绝",
            "inconclusive": "不确定",
            "not_repeatable": "未通过复测",
            "predicted": "待验证",
        }
        for source, counts in a.evidence.items():
            console.print(
                f"同条件方案  {source}  " + "  ".join(f"{states.get(k, k)} {v}" for k, v in counts.items())
            )
    if best:
        console.print(
            f"候选中预计最早首见  {best.via}  {seconds(best.first_los_s)}  {best.source} {best.trial or ''}"
        )
        if best.via != r.route_via and best.constraints:
            console.print(
                "[yellow]首见路线提示  " + "，".join(WARN.get(w, w) for w in best.constraints) + "[/]"
            )
    if model:
        console.print(
            f"解析路线  {r.route_via}  动作理论耗时 {seconds(r.theoretical_min_s)}  "
            + (
                f"到点 {seconds(model.arrival_s)}"
                if model.arrival_s is not None
                else f"首见 {seconds(model.first_los_s)}"
            )
        )
        if model.ready_s is not None:
            console.print(
                f"速度达标 {seconds(model.speed_ready_s)}  武器与速度就绪 {seconds(model.ready_s)}  "
                f"瞄准完成 {seconds(model.aim_complete_s)}  首枪机会 {seconds(model.shot_s)}"
            )
        c = r.calibration
        console.print(
            f"历史参数  {SUPPORT[a.empirical_status]}  {c.source}  n={c.sample_n}"
            + (f"  L{c.matched_level}" if c.matched_level >= 0 else "")
        )
        if r.empirical_mean_s is not None:
            console.print(
                f"动作估算  均值 {seconds(r.empirical_mean_s)}  P50 {seconds(r.empirical_median_s)}  "
                f"P90 {seconds(r.empirical_p90_s)}"
            )
    else:
        console.print(
            "解析路线  "
            + STATUS.get(r.status, r.status)
            + ("  " + seconds(r.theoretical_min_s) if r.theoretical_min_s is not None else "")
        )
    if a.deadline:
        d = a.deadline
        label = {"server_reference": "固定起点实测", "simulation": "模拟", "unavailable": "证据不足"}[d.basis]
        value = (
            "该事件无法判断"
            if d.meets_deadline is None
            else (("来得及，余量 " if d.meets_deadline else "来不及，超出 ") + seconds(abs(d.slack_s)))
        )
        console.print(
            f"[bold]截止 {seconds(d.deadline_s)}  {EVENT[d.event]}  {label}  "
            f"{d.via or ''} {d.trial or ''}  {seconds(d.time_s)}  {value}[/]"
        )
        if d.conditions:
            console.print(f"扰动组按时重复完成 {d.repeatable_conditions_by_deadline}/{d.conditions} 个条件")
    if a.jump_uncertainty:
        _jump_reference(console, a.jump_uncertainty, brief)
    if a.warnings:
        console.print("[yellow]注意  " + "，".join(WARN.get(w, w) for w in a.warnings) + "[/]")
    if brief or not model:
        return
    eligible = [c for c in r.candidates if not c.equivalent_to and c.status != "rejected"]
    if len(eligible) > 1:
        table = Table("途经", "首见或到点", "动作完成", "验证状态", title="解析候选 · 最早五条")
        for c in sorted(
            eligible,
            key=lambda v: v.predicted_los_s if v.predicted_los_s is not None else v.predicted_arrival_s or 0,
        )[:5]:
            t = c.predicted_los_s if c.predicted_los_s is not None else c.predicted_arrival_s
            table.add_row(
                c.via + (" *" if c.selected else ""), seconds(t), seconds(c.predicted_completion_s), c.status
            )
        console.print(table)
    table = Table("动作", "时间段 (s)", "时长", "并行项", title="解析动作时间线 · * 为关键路径")
    for n in r.timeline:
        table.add_row(
            n.node_id + (" *" if n.is_critical_path else ""),
            f"{n.start_s:.3f}–{n.end_s:.3f}",
            seconds(n.duration_s),
            ", ".join(n.parallel_with) or "—",
        )
    console.print(table)
    console.print(
        f"分项相加 {seconds(r.sum_subactions_s)}  并行节省 {seconds(r.parallel_time_saved_s)}  "
        f"移动距离 {r.distance_to_goal_hu:.1f} hu  终点 {tuple(round(x, 1) for x in r.goal_point)}"
    )

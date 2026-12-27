"""Read a moment, then call the frozen calculator exactly once."""

from __future__ import annotations

import math
from dataclasses import asdict

from .reader import RATE, DemoError, resolve_moment
from .state import (
    actor_input,
    attack_clock,
    crouching,
    foot,
    grounded,
    live,
    motion,
    selected,
)


def _summary(row, previous):
    sample = {"observed": row}
    try:
        live(row)
        sample["velocity_hu_s"] = motion(row, previous)
    except DemoError as e:
        sample["velocity_hu_s"] = None
        sample["reason"] = e.code
    return sample


def _end(actor, rows, frames, target, end, to_tick, goal):
    if target is not None:
        other = selected(rows, target)
        if actor["steamid"] == other.get("steamid"):
            raise DemoError("same_player", "目标不能是自己。比较本人后续位置请用 --to-tick。")
        live(other)
        grounded(other)
        return (
            foot(other),
            crouching(other) if goal == "first_los" else False,
            {
                "kind": "frozen_player",
                "observed": other,
            },
        )
    if to_tick is not None:
        if goal != "arrive_point":
            raise DemoError("invalid_input", "--to-tick 仅用于比较到点时间。")
        other = selected(frames[to_tick], actor["steamid"])
        live(other)
        grounded(other)
        elapsed = (to_tick - actor["tick"]) / RATE
        if (
            actor["team"] != other["team"]
            or actor["rounds_played"] != other.get("rounds_played")
            or other.get("game_time") is None
            or not math.isclose(other["game_time"] - actor["game_time"], elapsed, abs_tol=1e-6)
        ):
            raise DemoError("clock_gap", "前后两帧的回合、队伍或游戏时间不连续，无法比较。")
        return foot(other), False, {"kind": "later_position", "observed": other, "elapsed_s": elapsed}
    if not end or not end.strip():
        raise DemoError("invalid_input", "请输入报点或脚底坐标。")
    return end, False, {"kind": "point", "input": end}


def _marks(result, tick, rd):
    # Nearest playback indices only. The seconds in the unmodified V1 answer
    # remain authoritative. Do not put markers past round end or across a reset.
    if rd is None or result.answer.model is None:
        return {}
    marks = {}
    for name, seconds in result.answer.model.model_dump().items():
        if seconds is not None and tick + seconds * RATE <= rd.end_tick:
            marks[name.removesuffix("_s")] = tick + math.floor(seconds * RATE + 0.5)
    return marks


def query(
    replay,
    *,
    tick=None,
    number=None,
    at=None,
    player=None,
    target=None,
    end=None,
    to_tick=None,
    goal=None,
    stop=None,
    deadline=None,
):
    """An index, a state inspection, or a comparison against the V1 model."""
    destinations = sum(v is not None for v in (target, end, to_tick))
    if destinations > 1:
        raise DemoError("invalid_input", "一次只能指定一个目标。")
    if destinations and not player:
        raise DemoError("invalid_input", "请用 --player 指定起步玩家的名字或 SteamID。")
    if not destinations and any(v is not None for v in (goal, stop, deadline)):
        raise DemoError("invalid_input", "请用 --target、--end 或 --to-tick 指定目标。")
    if tick is None and number is None and at is None and player is None:
        return replay.index()
    tick, rd = resolve_moment(replay.rounds, tick, number, at)
    if to_tick is not None and (rd is None or not tick < to_tick <= rd.end_tick):
        raise DemoError("outside_round", "--to-tick 必须是同一计分回合内稍后的 Tick。")
    frames = replay.read([tick - 1, tick] + ([] if to_tick is None else [to_tick]))
    previous, rows = frames[tick - 1], frames[tick]
    if not rows:
        raise DemoError("missing_tick", f"Tick {tick} 没有有效玩家记录。没有用相邻帧代替。")
    moment = {
        "tick": tick,
        "players_in_frame": len(rows),
        "round": asdict(rd) if rd else None,
        "elapsed_s": (tick - rd.live_tick) / RATE if rd else None,
    }
    base = {"demo": replay.meta, "moment": moment}
    if not destinations:
        roster = [selected(rows, player)] if player is not None else rows
        return dict(base, kind="snapshot", players=[_summary(r, previous) for r in roster])

    from cs2_timing import __version__
    from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator
    from cs2_timing.atlas.inputs import OutOfScope
    from cs2_timing.geometry.engine_visibility import BUILD

    actor = selected(rows, player)
    goal = goal or ("first_los" if target is not None else "arrive_point")
    stop = stop or ("none" if goal == "arrive_point" else "counter_strafe")
    fields, derived, notes = actor_input(actor, previous, attack_clock(rows), needs_ready=stop != "none")
    derived["from_position"] = foot(selected(previous, actor["steamid"]))
    if actor["walking"]:
        notes.append("按这一刻的静步状态继续走，模型未推测玩家何时松开静步键。")
    if rd is None or tick == rd.end_tick or actor["rounds_played"] + 1 != rd.number:
        raise DemoError("inactive_round", "该帧不在可核对的有效回合内。可查看快照，未推算行动时间。")
    if to_tick is not None and any(
        e.get("user_steamid") == actor["steamid"] and tick < e["tick"] <= to_tick
        for e in replay.events.get("player_death", [])
    ):
        raise DemoError("not_alive", "所选两帧之间玩家已阵亡。")
    endpoint, duck, destination = _end(actor, rows, frames, target, end, to_tick, goal)
    if destination["kind"] == "frozen_player":
        notes.append("把目标固定在同一 Tick 的脚底坐标，不推演其后续走位。")
    if destination["kind"] == "later_position":
        notes.append("后帧只给出终点。实录间隔包含玩家的等待与其他操作，不能当作模型误差。")
    try:
        inputs = AtlasQuery(
            map_name=replay.meta["map"],
            **fields,
            end=endpoint,
            goal_mode=goal,
            target_crouching=duck,
            stop_mode=stop,
            deadline_s=deadline,
            preserve_coordinates=True,
        )
        result = TimingAtlasCalculator().calculate(inputs)
    except OutOfScope as exc:
        raise DemoError("out_of_scope", f"该组输入超出 V1 适用范围，未吸附或改写位置。{exc}") from exc
    except ValueError as exc:
        raise DemoError("invalid_input", str(exc)) from exc
    if result.answer.model and any(
        seconds is not None and tick + seconds * RATE > rd.end_tick
        for seconds in result.answer.model.model_dump().values()
    ):
        notes.append("部分预测事件超过本回合结束时刻，仅保留相对耗时，不给出跨回合的录像 Tick。")
    return dict(
        base,
        kind="timing",
        actor=actor,
        derived=derived,
        destination=destination,
        calculator={"version": __version__, "map_build": BUILD},
        prediction=result.model_dump(mode="json"),
        estimated_demo_ticks=_marks(result, tick, rd),
        recorded_next_gunfire=replay.next_fire(actor, rd),
        notes=notes,
    )

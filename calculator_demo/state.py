"""Translate one real frame into supported V1 ground inputs. No training fallbacks."""

from __future__ import annotations

import math

from .reader import RATE, DemoError

GUNS = {
    "AK-47": "ak47",
    "M4A1-S": "m4a1_silencer",
    "M4A4": "m4a4",
    "AWP": "awp",
    "SSG 08": "ssg08",
    "Galil AR": "galilar",
    "FAMAS": "famas",
    "MP9": "mp9",
    "MAC-10": "mac10",
    "Desert Eagle": "deagle",
    "USP-S": "usp_silencer",
    "Glock-18": "glock",
}
KNIVES = {
    "Bayonet",
    "M9 Bayonet",
    "Karambit",
    "Shadow Daggers",
    "Kukri",
    "Knife",
    "Knife T",
    "knife",
    "knife_t",
}


def weapon_name(name):
    if name in KNIVES or (name or "").endswith(" Knife"):
        return "knife"
    try:
        return GUNS[name]
    except KeyError:
        raise DemoError("unsupported_weapon", f"V1 未配置 {name or '未知武器'} 的移动和开枪条件。") from None


def require(row, *keys):
    missing = [
        k for k in keys if row.get(k) is None or (isinstance(row[k], float) and not math.isfinite(row[k]))
    ]
    if missing:
        raise DemoError("missing_state", "Demo 缺少必要字段 " + ", ".join(missing))


def selected(rows, who):
    if not rows:
        raise DemoError("missing_tick", "指定 Tick 没有可读取的玩家记录。不会改用相邻帧。")
    key = who.strip()
    matches = [r for r in rows if key == r.get("steamid")]
    if not matches:
        matches = [r for r in rows if (r.get("name") or "").casefold() == key.casefold()]
    if not key or not matches:
        raise DemoError(
            "player_not_found", f"该帧没有玩家 {who}。可选 " + "、".join(str(r.get("name")) for r in rows)
        )
    if len(matches) != 1:
        raise DemoError("ambiguous_player", f"玩家 {who} 不唯一，请用 SteamID 指定。")
    return matches[0]


def foot(row):
    require(row, "x", "y", "z")
    return [row[k] for k in ("x", "y", "z")]


def live(row):
    require(row, "alive", "team")
    if not row["alive"] or row["team"] not in (2, 3):
        raise DemoError("not_alive", f"{row.get('name')} 在这一刻已阵亡或不在场上。")


def grounded(row):
    require(row, "flags", "airborne", "move_type")
    if row["move_type"] != 2 or row["airborne"] or not (int(row["flags"]) & 1):
        raise DemoError("not_grounded", f"{row.get('name')} 不在正常接地状态，V1 不支持从空中或梯子起算。")


def crouching(row):
    require(row, "duck")
    if row["duck"] not in (0, 1):
        raise DemoError("partial_duck", f"{row.get('name')} 正在蹲下或起身，V1 无法表示中间姿态。")
    return row["duck"] == 1


def motion(row, previous):
    require(row, "steamid", "tick", "game_time", "team", "rounds_played")
    sid = row["steamid"]
    pair = [
        p
        for p in previous
        if sid not in ("", "0")
        and p.get("steamid") == sid
        and p["tick"] == row["tick"] - 1
        and p.get("team") == row["team"]
        and p.get("rounds_played") == row["rounds_played"]
        and p.get("alive")
    ]
    if len(pair) != 1:
        raise DemoError(
            "missing_previous_tick", f"缺少同一玩家连续的上一帧 Tick {row['tick'] - 1}，无法推算初速。"
        )
    prev = pair[0]
    require(prev, "game_time")
    if not math.isclose(row["game_time"] - prev["game_time"], 1 / RATE, abs_tol=1e-6):
        raise DemoError("clock_gap", "相邻记录的游戏时间未连续推进 1/64 秒，不能从中推算初速。")
    return [(b - a) * RATE for a, b in zip(foot(prev), foot(row))]


def attack_clock(rows):
    """Identify the attack counter scale from this frame only.

    At deploy/reload the pawn's seconds and the weapon's tick + fraction
    normally point to the same time. Demo indices have a different origin.
    Never fit the clock using events after the selected tick.
    """
    candidates = set()
    for r in rows:
        if not r.get("alive"):
            continue
        n, frac, sec = (r.get(k) for k in ("next_primary_tick", "next_primary_fraction", "next_attack_s"))
        if None in (n, frac, sec) or n <= 0 or sec <= 0:
            continue
        for rate in (RATE, 2 * RATE):
            if abs(n / rate + frac / RATE - sec) <= 0.001:
                candidates.add(rate)
    if len(candidates) == 1:
        return candidates.pop()
    return None


def weapon_wait(actor, rate):
    require(actor, "reloading", "clip", "next_primary_tick", "next_primary_fraction", "next_attack_s")
    if actor["clip"] <= 0 and not actor["reloading"]:
        raise DemoError("empty_clip", "弹匣已空且尚未换弹，无法给出该枪的首枪机会。")
    now = actor["game_time"]
    n, fraction = actor["next_primary_tick"], actor["next_primary_fraction"]
    if n < 0 or not 0 <= fraction <= 1:
        raise DemoError("weapon_clock", "武器计时字段异常，不能判断开枪条件。")
    if not rate and n / RATE + fraction / RATE > now:
        raise DemoError("weapon_clock", "该帧无法核对武器时钟，不能可靠计算剩余冷却。可改查纯移动。")
    primary = n / (rate or RATE) + fraction / RATE
    remaining = max(0.0, primary - now, actor["next_attack_s"] - now)
    if remaining > 6 or (actor["reloading"] and remaining <= 0):
        raise DemoError("weapon_clock", "换弹或攻击的剩余时间无法确认。")
    return remaining


def actor_input(actor, previous, rate, *, needs_ready):
    live(actor)
    require(
        actor,
        "warmup",
        "freeze",
        "paused",
        "defusing",
        "velocity_modifier",
        "walking",
        "scoped",
        "yaw",
        "pitch",
        "weapon",
        "flash_duration",
    )
    if actor["warmup"] or actor["freeze"] or actor["paused"]:
        raise DemoError("inactive_round", "所选时刻处于热身、冻结或暂停阶段。")
    if actor["defusing"] or actor["velocity_modifier"] != 1:
        raise DemoError("restricted_motion", "拆包或受击减速尚未结束，V1 无法继承该状态。")
    grounded(actor)
    delta = motion(actor, previous)
    speed = math.hypot(*delta[:2])
    if speed > 250:
        raise DemoError(
            "excess_speed", f"相邻帧推算的水平速度为 {speed:.6f} hu/s，超过 V1 的 250 hu/s 上限。未压低速度。"
        )
    duck = crouching(actor)
    if actor["scoped"] and duck:
        raise DemoError("combined_posture", "蹲姿与开镜同时存在，V1 无法同时表达。")
    weapon = weapon_name(actor["weapon"])
    posture = "scoped" if actor["scoped"] else "crouch" if duck else "walk" if actor["walking"] else "stand"
    notes = []
    if delta[2]:
        notes.append("该帧已接地。Z 位移留在实录中，地面模型只接收水平初速。")
    if actor["flash_duration"] > 0:
        notes.append("有闪光持续时间记录，不能据此确定还剩多久。预测忽略致盲，首见仅指几何通视。")
    pending = 0.0
    if needs_ready and weapon != "knife":
        pending = weapon_wait(actor, rate)
        if pending and not actor["reloading"]:
            notes.append("武器的剩余攻击限制按内核的并行武器等待时间传入，可能来自射击冷却或切枪。")
    fields = {
        "start": foot(actor),
        "yaw": actor["yaw"],
        "pitch": actor["pitch"],
        "weapon": weapon,
        "posture": posture,
        "action": "shift_walk_move" if actor["walking"] else "rifle_move",
        "vel": (delta[0], delta[1], 0.0),
        "reload_remaining_s": pending if actor.get("reloading") else 0.0,
        "weapon_deploy_remaining_s": 0.0 if actor.get("reloading") else pending,
    }
    derived = {
        "velocity_hu_s": delta,
        "from_tick": actor["tick"] - 1,
        "method": "backward_position_difference",
        "attack_clock_hz": rate,
        "weapon_wait_s": pending if needs_ready and weapon != "knife" else None,
    }
    return fields, derived, notes

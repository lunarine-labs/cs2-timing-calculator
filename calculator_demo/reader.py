"""Minimal Source 2 file reader. Only the requested frames are materialized."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from importlib.metadata import version
from pathlib import Path

RATE = 64
RULES = "CCSGameRulesProxy.CCSGameRules."
PAWN = "CCSPlayerPawn."
FIELDS = {
    "X": "x",
    "Y": "y",
    "Z": "z",
    "pitch": "pitch",
    "yaw": "yaw",
    "team_num": "team",
    "is_alive": "alive",
    "health": "hp",
    "active_weapon_name": "weapon",
    "duck_amount": "duck",
    "is_airborne": "airborne",
    "is_walking": "walking",
    "is_scoped": "scoped",
    "is_in_reload": "reloading",
    "flash_duration": "flash_duration",
    "move_type": "move_type",
    "game_time": "game_time",
    PAWN + "m_fFlags": "flags",
    PAWN + "m_bIsDefusing": "defusing",
    PAWN + "m_flVelocityModifier": "velocity_modifier",
    PAWN + "CCSPlayer_WeaponServices.m_flNextAttack": "next_attack_s",
    "next_primary_attack_tick": "next_primary_tick",
    "Weapon.m_flNextPrimaryAttackTickRatio": "next_primary_fraction",
    "Weapon.m_iClip1": "clip",
    RULES + "m_totalRoundsPlayed": "rounds_played",
    RULES + "m_bWarmupPeriod": "warmup",
    RULES + "m_bFreezePeriod": "freeze",
    RULES + "m_bGamePaused": "paused",
}


class DemoError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Round:
    number: int
    live_tick: int
    end_tick: int
    winner: str

    def contains(self, tick):
        return self.live_tick <= tick <= self.end_tick


def round_index(events):
    """Pair a freeze end with its own scored end, even after warmups or restarts."""
    starts = sorted(r["tick"] for r in events.get("round_start", []))
    freezes = sorted(events.get("round_freeze_end", []), key=lambda e: e["tick"])
    previous = -1
    result = []
    for row in sorted(events.get("round_end", []), key=lambda e: e["tick"]):
        end = row["tick"]
        if row.get("winner") not in ("T", "CT") or row.get("warmup"):
            continue
        begin = max((s for s in starts if s <= end), default=-1)
        live = [
            r for r in freezes if previous < r["tick"] < end and r["tick"] >= begin and not r.get("warmup")
        ]
        previous = end
        if len(live) != 1 or live[0].get("rounds_played") is None:
            continue
        result.append(Round(int(live[0]["rounds_played"]) + 1, live[0]["tick"], end, row["winner"]))
    return result


def elapsed_ticks(text):
    """Seconds since the freeze ended, or M:SS.s. Never a countdown clock."""
    try:
        parts = text.strip().split(":")
        if len(parts) > 2 or (len(parts) == 2 and not parts[0].isdigit()):
            raise ValueError
        seconds = Decimal(parts[-1])
        if not seconds.is_finite() or seconds < 0 or (len(parts) == 2 and seconds >= 60):
            raise ValueError
        if len(parts) == 2:
            seconds += int(parts[0]) * 60
        if seconds > 86400:
            raise ValueError
        return int((seconds * RATE).to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, ArithmeticError):
        raise DemoError("invalid_input", "--at 需要非负的开局经过秒数或 分:秒，例如 12.5 或 1:10。") from None


def resolve_moment(rounds, tick, number, at):
    if tick is not None:
        if tick < 0 or tick > 2147483647 or number is not None or at is not None:
            raise DemoError("invalid_input", "请输入有效的 Demo Tick，不能与 --round 或 --at 混用。")
        return tick, next((r for r in rounds if r.contains(tick)), None)
    if number is None:
        raise DemoError("invalid_input", "请提供 --tick，或 --round 配合 --at。")
    matches = [r for r in rounds if r.number == number]
    if len(matches) != 1:
        raise DemoError(
            "ambiguous_round" if matches else "missing_round",
            "该回合有重开记录或缺少完整边界。请查看回合索引，直接指定 --tick。",
        )
    r = matches[0]
    target = r.live_tick + elapsed_ticks(at if at is not None else "0")
    if not r.contains(target):
        raise DemoError("outside_round", f"超出该回合范围 {r.live_tick}–{r.end_tick}。不会自动跳到下一回合。")
    return target, r


def _rows(df):
    if df.empty:
        return []
    # Never let an unsigned 64-bit SteamID pass through a mixed numeric Series.
    import pandas as pd

    rows = df.rename(columns=FIELDS).to_dict("records")
    for row in rows:
        for key, val in row.items():
            if pd.isna(val):
                row[key] = None
            elif key.endswith("steamid"):
                row[key] = None if isinstance(val, float) else str(val)
    return rows


def _parse(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except BaseException as exc:
        # PyO3 raises PanicException (not Exception) for some damaged recordings.
        if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
            raise
        raise DemoError(
            "parse_error", f"无法读取 Demo，请检查文件是否完整、已解压且为 CS2 录像。{str(exc)[:160]}"
        ) from exc


class Replay:
    def __init__(self, file):
        from demoparser2 import DemoParser

        self.file = Path(file).resolve()
        if self.file.suffix.lower() != ".dem" or not self.file.is_file():
            raise DemoError("invalid_demo", "请指定本地已解压的 .dem 文件。")
        self.original = self._signature()
        with self.file.open("rb") as f:
            if f.read(8) != b"PBDEMS2\x00" or self.original[0] < 32:
                raise DemoError("invalid_demo", "该文件没有完整的 CS2 Demo 文件头。")
            f.seek(0)
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        self.parser = _parse(DemoParser, str(self.file))
        header = _parse(self.parser.parse_header)
        self.meta = {
            "file": self.file.name,
            "sha256": digest,
            "map": header.get("map_name"),
            "patch": header.get("patch_version"),
            "parser": version("demoparser2"),
            "tick_rate_hz": RATE,
        }
        if not self.meta["map"]:
            raise DemoError("missing_map", "Demo 文件头没有地图名称。")
        ev = _parse(
            self.parser.parse_events,
            ["round_start", "round_freeze_end", "round_end", "weapon_fire", "player_death"],
            other=[RULES + "m_totalRoundsPlayed", RULES + "m_bWarmupPeriod"],
        )
        self.events = {name: _rows(rows) for name, rows in ev}
        self.rounds = round_index(self.events)
        self._frames = {}
        self.check_file()

    def _signature(self):
        stat = self.file.stat()
        return stat.st_size, stat.st_mtime_ns

    def check_file(self):
        if self._signature() != self.original:
            raise DemoError("changed_demo", "读取期间录像内容发生变化，请等录制或复制完成后重试。")

    def index(self):
        roster = _rows(_parse(self.parser.parse_player_info))
        self.check_file()
        return {
            "kind": "index",
            "demo": self.meta,
            "rounds": [asdict(r) for r in self.rounds],
            "players": roster,
        }

    def read(self, ticks):
        """Do not interpolate or ask for all frames when ticks is empty."""
        missing = sorted(t for t in set(ticks) if t >= 0 and t not in self._frames)
        if missing:
            table = _parse(self.parser.parse_ticks, list(FIELDS), ticks=missing)
            frames = {t: [] for t in missing}
            for row in _rows(table):
                if row.get("tick") in frames and row.get("team") in (2, 3):
                    frames[row["tick"]].append(row)
            if len(self._frames) + len(missing) > 256:
                self._frames = {t: self._frames[t] for t in ticks if t in self._frames}
            self._frames.update(frames)
        self.check_file()
        return {t: self._frames.get(t, []) for t in ticks}

    def next_fire(self, actor, rd):
        """The recorded weapon_fire event carries no target or hit claim."""
        if rd is None or actor.get("steamid") in (None, "0"):
            return None
        sid, tick = actor["steamid"], actor["tick"]
        death = min(
            (
                e["tick"]
                for e in self.events.get("player_death", [])
                if e.get("user_steamid") == sid and tick <= e["tick"] <= rd.end_tick
            ),
            default=rd.end_tick,
        )
        shots = [
            e
            for e in self.events.get("weapon_fire", [])
            if e.get("user_steamid") == sid
            and tick < e["tick"] <= death
            and (e.get("weapon") or "").removeprefix("weapon_") in FIREARMS
        ]
        if not shots:
            return None
        e = min(shots, key=lambda s: s["tick"])
        return {
            "event": "weapon_fire",
            "tick": e["tick"],
            "weapon": e["weapon"],
            "elapsed_s": (e["tick"] - tick) / RATE,
            "target": None,
        }


# Only classify positive gun events. Knife swings and throws also emit weapon_fire.
FIREARMS = frozenset(
    [
        "ak47",
        "aug",
        "awp",
        "bizon",
        "cz75a",
        "deagle",
        "elite",
        "famas",
        "fiveseven",
        "g3sg1",
        "galilar",
        "glock",
        "hkp2000",
        "m249",
        "mac10",
        "mag7",
        "m4a1",
        "m4a1_silencer",
        "mp5sd",
        "mp7",
        "mp9",
        "negev",
        "nova",
        "p250",
        "p90",
        "revolver",
        "sawedoff",
        "scar20",
        "sg556",
        "ssg08",
        "tec9",
        "ump45",
        "usp_silencer",
        "xm1014",
    ]
)

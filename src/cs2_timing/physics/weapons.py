"""CS2 weapon specification registry backed by configs/weapons.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from cs2_timing.config import load_yaml_config


@dataclass(frozen=True)
class WeaponSpec:
    name: str
    slot: str
    max_speed: float
    scoped_speed: float
    deploy_time: float
    scope_time: float
    unscope_time: float
    reload_time: float
    fire_interval: float
    recoil_recovery_stand: float
    effective_range: float
    body_ttk_armored: float
    first_shot_lethality: float
    fuse_time: float = 0.0
    pin_pull_time: float = 0.0

    @property
    def accurate_speed_threshold(self) -> float:
        return 0.34 * self.max_speed

    @property
    def walk_speed(self) -> float:
        return 0.52 * self.max_speed

    @property
    def crouch_speed(self) -> float:
        return 0.34 * self.max_speed


_ALIASES: dict[str, str] = {
    "weapon_ak47": "ak47",
    "ak-47": "ak47",
    "weapon_m4a1_silencer": "m4a1_silencer",
    "m4a1-s": "m4a1_silencer",
    "m4a1s": "m4a1_silencer",
    "weapon_m4a1": "m4a4",
    "weapon_m4a4": "m4a4",
    "m4a4": "m4a4",
    "weapon_awp": "awp",
    "weapon_ssg08": "ssg08",
    "scout": "ssg08",
    "weapon_galilar": "galilar",
    "galil": "galilar",
    "weapon_famas": "famas",
    "weapon_mp9": "mp9",
    "weapon_mac10": "mac10",
    "weapon_deagle": "deagle",
    "desert eagle": "deagle",
    "weapon_usp_silencer": "usp_silencer",
    "usp-s": "usp_silencer",
    "weapon_glock": "glock",
    "glock-18": "glock",
    "weapon_knife": "knife",
    "knife_t": "knife",
    "weapon_flashbang": "flashbang",
    "weapon_smokegrenade": "smokegrenade",
}


@lru_cache(maxsize=1)
def _weapon_table() -> dict[str, WeaponSpec]:
    cfg = load_yaml_config("weapons.yaml")
    out: dict[str, WeaponSpec] = {}
    for name, raw in cfg["weapons"].items():
        out[name] = WeaponSpec(name=name, **raw)
    return out


def calculator_weapon(name: str) -> str:
    """Interactive input must not use the demo parser's permissive AK fallback."""
    key = name.strip().lower()
    key = _ALIASES.get(key, key.replace(" ", "_"))
    key = _ALIASES.get(key, key).removeprefix("weapon_")
    key = {"m4a1": "m4a1_silencer", "usp": "usp_silencer"}.get(key, key)
    if key not in _weapon_table():
        raise ValueError(f"Unknown weapon {name!r}. Supported: {', '.join(list_weapons())}")
    return key


def normalize_weapon_name(name: str) -> str:
    key = name.strip().lower().replace(" ", "_")
    if key in _ALIASES:
        return _ALIASES[key]
    if key.startswith("weapon_"):
        key = key[len("weapon_") :]
    if key in _weapon_table():
        return key
    if "knife" in key or "bayonet" in key or "karambit" in key:
        return "knife"
    if "m4a1" in key:
        return "m4a1_silencer"
    if "usp" in key:
        return "usp_silencer"
    if "glock" in key:
        return "glock"
    if "ak" in key:
        return "ak47"
    if "awp" in key:
        return "awp"
    return "ak47"


def get_weapon_spec(name: str) -> WeaponSpec:
    table = _weapon_table()
    return table[normalize_weapon_name(name)]


def list_weapons(slots: tuple[str, ...] | None = None) -> list[str]:
    table = _weapon_table()
    if slots is None:
        return list(table.keys())
    return [k for k, v in table.items() if v.slot in slots]

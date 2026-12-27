"""Read the frozen, aggregated measurement bank for matched estimates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from cs2_timing.atlas.schema import CalibrationMatchInfo, ConditionStat
from cs2_timing.physics.weapons import get_weapon_spec, normalize_weapon_name

DEFAULT_BANK_DIR = Path("data/atlas")
SUFFICIENT_N = 25
LOW_SAMPLE_N = 5
SHRINKAGE_KAPPA = 15.0

DIST_BIN_EDGES = [0.0, 400.0, 800.0, 1300.0, 2000.0, 99999.0]
DIST_BIN_LABELS = ["0-400hu", "400-800hu", "800-1300hu", "1300-2000hu", "2000+hu"]
DIST_BIN_CENTERS = [250.0, 600.0, 1050.0, 1650.0, 2400.0]


def classify_weapon(weapon: str) -> str:
    w = normalize_weapon_name(weapon)
    if w == "knife":
        return "knife"
    if w == "awp":
        return "awp"
    spec = get_weapon_spec(w)
    if spec.slot in ("pistol", "secondary"):
        return "pistol"
    if spec.slot == "smg" or w in ("mp9", "mac10"):
        return "smg"
    if w == "ssg08":
        return "scout"
    if spec.slot == "utility":
        return "utility"
    return "rifle"


def classify_terrain(total_turn_deg: float, elevation_gain_hu: float) -> str:
    if elevation_gain_hu >= 48.0:
        return "vertical_climb"
    if total_turn_deg >= 110.0:
        return "multi_corner"
    return "flat_direct"


def classify_dist_bin(dist_hu: float) -> str:
    for i in range(len(DIST_BIN_LABELS)):
        if dist_hu < DIST_BIN_EDGES[i + 1]:
            return DIST_BIN_LABELS[i]
    return DIST_BIN_LABELS[-1]


def _sufficiency(n: int) -> str:
    if n >= SUFFICIENT_N:
        return "sufficient"
    if n >= LOW_SAMPLE_N:
        return "low_sample"
    return "missing"


class TimingParameterBank:
    """Query wrapper for the Conditioned Timing Parameter Bank."""

    def __init__(self, stats: list[ConditionStat], metadata: dict[str, Any] | None = None) -> None:
        self.stats = stats
        self.by_key: dict[str, ConditionStat] = {s.bucket_key: s for s in stats}
        self.metadata = metadata or {}

    @classmethod
    def load(cls, bank_dir: Path | None = None) -> "TimingParameterBank":
        if bank_dir is None:
            from cs2_timing.config import resource_root

            bank_dir = resource_root() / DEFAULT_BANK_DIR
        p = bank_dir / "timing_param_bank.json"
        if not p.exists():
            # A calculation must never train, harvest or overwrite an input directory.
            return cls([], metadata={"total_observations": 0, "missing_file": str(p)})
        raw = json.loads(p.read_text(encoding="utf-8"))
        stats = [ConditionStat(**b) for b in raw.get("buckets", [])]
        return cls(stats, metadata=raw.get("metadata", {}))

    def _lookup_source(
        self,
        source: str,
        goal_mode: str,
        map_name: str,
        action: str,
        weapon_class: str,
        terrain_bin: str,
        dist_bin: str,
    ) -> CalibrationMatchInfo | None:
        """Hierarchical Empirical-Bayes shrinkage lookup within a single data source."""
        chain = [
            (0, f"L0|{source}|{goal_mode}|*|{action}|*|*|*"),
            (1, f"L1|{source}|{goal_mode}|*|{action}|*|*|{dist_bin}"),
            (2, f"L2|{source}|{goal_mode}|*|{action}|{weapon_class}|*|{dist_bin}"),
            (3, f"L3|{source}|{goal_mode}|{map_name}|{action}|{weapon_class}|*|{dist_bin}"),
            (4, f"L4|{source}|{goal_mode}|{map_name}|{action}|{weapon_class}|{terrain_bin}|{dist_bin}"),
        ]
        found = [(lvl, self.by_key[k]) for lvl, k in chain if k in self.by_key]
        if not found:
            return None

        # Start from prior ratio=1.05 (mean), 1.02 (median), 1.18 (p90), 0.12 (std) and shrink upward
        r_mean, r_med, r_p90, r_std = 1.05, 1.02, 1.18, 0.12
        primary_lvl, primary_st = found[0]
        for lvl, st in found:
            if st.n < LOW_SAMPLE_N and lvl != primary_lvl:
                continue
            w = st.n / (st.n + SHRINKAGE_KAPPA)
            r_mean = w * st.ratio_mean + (1.0 - w) * r_mean
            r_med = w * st.ratio_median + (1.0 - w) * r_med
            r_p90 = w * st.ratio_p90 + (1.0 - w) * r_p90
            r_std = w * st.ratio_std + (1.0 - w) * r_std
            if st.n >= LOW_SAMPLE_N:
                primary_lvl, primary_st = lvl, st

        # Report support for the displayed bucket, not its largest ancestor.
        eff_suff = _sufficiency(primary_st.n)
        r_p90 = max(r_p90, r_mean, r_med)
        return CalibrationMatchInfo(
            source=source,
            matched_level=primary_lvl,
            matched_bucket_key=primary_st.bucket_key,
            sample_n=primary_st.n,
            shrinkage_weight=round(primary_st.n / (primary_st.n + SHRINKAGE_KAPPA), 3),
            ratio_mean=round(r_mean, 4),
            ratio_median=round(r_med, 4),
            ratio_p90=round(r_p90, 4),
            ratio_std=round(r_std, 4),
            sufficiency=eff_suff,  # type: ignore[arg-type]
        )

    def lookup(
        self,
        *,
        goal_mode: str,
        map_name: str,
        action: str,
        weapon: str,
        total_turn_deg: float,
        elevation_gain_hu: float,
        dist_hu: float,
        source_preference: str = "auto",
    ) -> CalibrationMatchInfo:
        """Query the parameter bank with smooth distance interpolation and multi-source fallback."""
        wc = classify_weapon(weapon)
        tb = classify_terrain(total_turn_deg, elevation_gain_hu)
        db = classify_dist_bin(dist_hu)

        # Priority order: human_calib (if explicit) -> pro_match -> real_cs2_bot
        if source_preference == "auto":
            order = ["pro_match", "real_cs2_bot", "human_calib"]
        else:
            order = [source_preference]

        all_found: dict[str, CalibrationMatchInfo] = {}
        for src in order:
            m = self._lookup_source(src, goal_mode, map_name, action, wc, tb, db)
            if m is not None:
                all_found[src] = m

        if not all_found:
            return CalibrationMatchInfo(
                source="theory_prior",
                matched_level=-1,
                matched_bucket_key=f"MISSING|{goal_mode}|{map_name}|{action}|{wc}|{tb}|{db}",
                sample_n=0,
                shrinkage_weight=0.0,
                ratio_mean=1.05,
                ratio_median=1.02,
                ratio_p90=1.20,
                ratio_std=0.12,
                sufficiency="missing",
                recommended_experiment=f"cs2timing atlas-calibrate --map {map_name} --capture-seconds 75",
            )

        # Pick highest-priority source: prefer map-specific sufficient source (L3/L4) first,
        # otherwise prefer pro_match if it has sufficient hierarchy support, else real_cs2_bot.
        chosen = all_found[next(iter(all_found))]
        if source_preference == "auto":
            picked = False
            for src in ("pro_match", "real_cs2_bot", "human_calib"):
                if src in all_found and all_found[src].matched_level >= 3 and all_found[src].sample_n >= LOW_SAMPLE_N:
                    chosen = all_found[src]
                    picked = True
                    break
            if not picked:
                for src in ("pro_match", "real_cs2_bot", "human_calib"):
                    if src in all_found and all_found[src].sufficiency == "sufficient":
                        chosen = all_found[src]
                        break

        # Smooth linear interpolation across adjacent distance bins so predictions have zero step jumps!
        idx = DIST_BIN_LABELS.index(db)
        center = DIST_BIN_CENTERS[idx]
        neighbor_idx = idx + 1 if (dist_hu > center and idx + 1 < len(DIST_BIN_LABELS)) else (idx - 1 if (dist_hu < center and idx > 0) else idx)
        if neighbor_idx != idx:
            nb = self._lookup_source(chosen.source, goal_mode, map_name, action, wc, tb, DIST_BIN_LABELS[neighbor_idx])
            if nb is not None and nb.matched_level == chosen.matched_level and nb.sufficiency == chosen.sufficiency:
                span = abs(DIST_BIN_CENTERS[neighbor_idx] - center)
                alpha = float(np.clip(abs(dist_hu - center) / max(span, 1.0), 0.0, 0.5))
                chosen.ratio_mean = round((1.0 - alpha) * chosen.ratio_mean + alpha * nb.ratio_mean, 4)
                chosen.ratio_median = round((1.0 - alpha) * chosen.ratio_median + alpha * nb.ratio_median, 4)
                chosen.ratio_p90 = round(max((1.0 - alpha) * chosen.ratio_p90 + alpha * nb.ratio_p90, chosen.ratio_mean, chosen.ratio_median), 4)
                chosen.ratio_std = round((1.0 - alpha) * chosen.ratio_std + alpha * nb.ratio_std, 4)

        chosen.all_sources_summary = {
            src: {
                "level": info.matched_level,
                "n": info.sample_n,
                "ratio_mean": info.ratio_mean,
                "ratio_median": info.ratio_median,
                "ratio_p90": info.ratio_p90,
                "sufficiency": info.sufficiency,
            }
            for src, info in all_found.items()
        }
        if chosen.sufficiency != "sufficient" or chosen.matched_level < 3:
            chosen.recommended_experiment = (
                f"Low/coarse empirical coverage (L{chosen.matched_level}, n={chosen.sample_n}) for "
                f"{map_name}/{action}/{wc}/{db}. Run: cs2timing atlas-calibrate --map {map_name}"
            )
        return chosen

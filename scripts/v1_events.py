"""Extract fixed-input events from existing trials without re-running CS2."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "src/cs2_timing/atlas"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def export():
    records = defaultdict(dict)
    raw = read(ROOT / "tests/fixtures/nominal.json")
    for key, book in read(ATLAS / "robust_trials.json").items():
        for arm, candidate in book["candidates"].items():
            rows = [
                r
                for r in raw
                if r["condition"] == "nominal"
                and r["arm"] == arm
                and r["limit"] == book["budget_ticks"]
                and r["via"] == candidate["via"]
            ]
            if (
                len(rows) != book["repeats"]
                or sorted(r["rep"] for r in rows) != [0, 1, 2]
                or len({r["level"] for r in rows}) != 1
                or not all(
                    r["initial"]["verified"] and r["forecast"]["shot_s"] == candidate["forecast"]["shot_s"]
                    for r in rows
                )
            ):
                raise ValueError(f"Unmatched Phase 9 reference {arm}")
            if candidate["nominal_repeatable"] and (
                not all(r["strict"] and r["aim_verified"] for r in rows)
                or median(r["shot"] for r in rows) != candidate["nominal_observed_s"]
            ):
                raise ValueError(f"Unverified discharge for {arm}")
            records[key][arm] = [
                {
                    "source": f"{r['folder']}/{r['id']}",
                    "rep": r["rep"],
                    "first_los_s": r["los"],
                    "ready_s": r["threshold"],
                    "shot_s": r["shot"],
                    "success": r["strict"],
                    "actual_start": r["initial"]["xyz"],
                }
                for r in rows
            ]
    contact = read(ROOT / "tests/fixtures/contact.json")
    for key, trials in read(ATLAS / "contact_trials.json").items():
        for test in trials:
            if test["status"] != "repeat_verified":
                continue
            phase, name = test["trial"].split("/", 1)
            batch = "motion_geo" + ("" if phase == "original" else phase)
            rows = [
                r
                for r in contact
                if r["batch"] == batch
                and r["id"] == name
                and r["via"] == test["via"]
                and r["limit"] == test["budget_ticks"]
            ]
            if (
                len(rows) != test["attempts"]
                or sorted(r["rep"] for r in rows) != list(range(test["attempts"]))
                or not all(r["strict"] for r in rows)
                or median(r["shot"] for r in rows) != test["shot_s"]
                or median(r["los"] for r in rows) != test["los_s"]
            ):
                raise ValueError(f"Unmatched contact reference {test['trial']}")
            records[key][test["trial"]] = [
                {
                    "source": f"{batch}/{name}",
                    "rep": r["rep"],
                    "first_los_s": r["los"],
                    "ready_s": r["threshold"],
                    "shot_s": r["shot"],
                    "success": r["strict"],
                }
                for r in rows
            ]
    return dict(records)


if __name__ == "__main__":
    records = export()
    (ATLAS / "fixed_events.json").write_text(
        json.dumps(records, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf8"
    )

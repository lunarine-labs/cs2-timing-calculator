"""Versioned local depth measurements for player sightlines, independent of path IDs.

Only the target, viewing direction and distance enter the lookup. All other
queries use the existing AWMH mesh. Keep obstacle rays separate from nav rays.
"""

import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).with_name("reference")
BUILD = "2000955"


@lru_cache(maxsize=16)
def with_world(ctx, state):
    if state not in ("default", "mesh_only", "connector_open"):
        raise ValueError("Unknown visibility state")
    if state == "connector_open" and ctx.map_name != "de_overpass":
        raise ValueError("Connector door state only applies to Overpass")
    return (
        ctx if ctx.visibility_state == state else replace(ctx, visibility_state=state)
    )


@lru_cache(maxsize=16)
def _depths(level, state):
    stem = DATA / f"{level}_{state}"
    if not stem.with_suffix(".json").exists():
        return {}
    items = json.loads(stem.with_suffix(".json").read_text())
    with np.load(stem.with_suffix(".npz"), allow_pickle=False) as depths:
        return {tuple(np.round(t["Target"], 4)): (t, depths[t["Key"]]) for t in items}


def reference(ctx):
    mode = getattr(ctx, "visibility_state", "default")
    path = getattr(getattr(ctx, "vis", None), "path", None)
    if mode == "mesh_only" or not path or Path(path).parent.parent.name != BUILD:
        return {}
    return _depths(ctx.map_name, mode)


def extra_reference(ctx):
    if getattr(ctx, "visibility_state", "default") != "default":
        return {}
    return _depths(ctx.map_name, "extension")


def trace_many(ctx, starts, ends, *, coverage=False, paired=False):
    raw = ctx.vis.is_visible_many(starts, ends)
    primary = reference(ctx)
    extra = extra_reference(ctx) if primary else {}
    tiles = primary.keys() | extra.keys()
    if not tiles or not len(ends):
        return (raw, [False] * len(ends)) if coverage else raw
    # Most batched path queries share the same two target points.
    selected = {}
    if paired:
        # The path sampler emits alternating head/chest rays to one target.
        for i, end in enumerate(ends[:2]):
            key = tuple(round(v, 4) for v in end)
            if key in tiles:
                selected[key] = np.arange(i, len(ends), 2)
    else:
        known = {}
        for idx, end in enumerate(ends):
            point = tuple(end)
            if point not in known:
                key = tuple(round(v, 4) for v in point)
                known[point] = key if key in tiles else None
            key = known[point]
            if key is not None:
                selected.setdefault(key, []).append(idx)
    if not selected:
        return (raw, [False] * len(ends)) if coverage else raw
    result = np.array(raw, dtype=bool, copy=True)
    covered = np.zeros(len(ends), dtype=bool)
    eyes = np.asarray(starts)
    # Original high-resolution tiles take priority over additional angular domains.
    for layer in (primary, extra):
        for key, indices in selected.items():
            if key not in layer:
                continue
            t, image = layer[key]
            axis = t["Axis"]
            points = eyes[indices] - t["Target"]
            dist = points[:, axis] * t["Sign"]
            valid = (
                (dist > t.get("MinRange", 0))
                & (dist < t["Range"] - 1 / 32)
                & ~covered[indices]
            )
            uv = (
                np.delete(points, axis, axis=1)
                * 512
                / np.where(valid, dist, 1)[:, None]
            )
            px = (uv - [t["U"], t["W"]]) * t["Density"]
            valid &= ((px >= 0) & (px <= [t["Width"] - 1, t["Height"] - 1])).all(1)
            u, w = np.rint(px[valid]).astype(int).T
            depths = image[w, u] / 32
            measured = depths > 0
            dst = np.asarray(indices)[valid][measured]
            result[dst] = depths[measured] > dist[valid][measured]
            covered[dst] = True
    return (result.tolist(), covered.tolist()) if coverage else result.tolist()

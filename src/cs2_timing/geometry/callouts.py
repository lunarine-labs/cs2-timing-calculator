"""Walkable callout representatives shared by the CLI and LOS planner."""

import numpy as np

from .map_loader import load_map_context


def list_map_callouts(map_name: str, *, include_one_way_starts: bool = False) -> list[dict[str, object]]:
    """Return every navigable callout name on `map_name` with representative walkable 3D centroid."""
    ctx = load_map_context(map_name)
    mask = (
        ctx.playable_start_mask
        if (include_one_way_starts and len(ctx.playable_start_mask) == len(ctx.area_callouts))
        else ctx.main_scc_mask
    )
    groups: dict[str, list[int]] = {}
    for idx, cname in enumerate(ctx.area_callouts):
        if len(mask) == len(ctx.area_callouts) and not bool(mask[idx]):
            continue
        groups.setdefault(cname, []).append(idx)

    out: list[dict[str, object]] = []
    for cname in sorted(groups.keys()):
        idxs = groups[cname]
        pts = ctx.centroids[idxs]
        weights = np.maximum(ctx.area_sizes[idxs], 1.0)
        mean_pt = np.average(pts, axis=0, weights=weights)
        # Snap representative point to closest actual walkable centroid inside that callout
        best_local = idxs[int(np.argmin(np.sum((pts - mean_pt) ** 2, axis=1)))]
        c = ctx.centroids[best_local]
        out.append(
            {
                "callout": cname,
                "num_nav_areas": len(idxs),
                "pos": (round(float(c[0]), 1), round(float(c[1]), 1), round(float(c[2]), 1)),
            }
        )
    return out

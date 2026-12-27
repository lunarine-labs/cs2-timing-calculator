"""Point-to-polygon distance checks used by the location validator."""

from __future__ import annotations

import math


def _point_in_poly_2d(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    """Ray-casting 2D point-in-polygon check."""
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _dist_point_to_segment_2d(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dist_to_poly_2d(px: float, py: float, poly: list[tuple[float, float]]) -> float:
    if _point_in_poly_2d(px, py, poly):
        return 0.0
    n = len(poly)
    if n == 0:
        return float("inf")
    if n == 1:
        return math.hypot(px - poly[0][0], py - poly[0][1])
    best = float("inf")
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        d = _dist_point_to_segment_2d(px, py, ax, ay, bx, by)
        if d < best:
            best = d
    return best

"""Real CS2 map geometry: NavMesh pathfinding, terrain classification, and 3D BVH visibility."""

from cs2_timing.geometry.map_loader import MapContext, clear_map_cache, load_map_context
from cs2_timing.geometry.navigation import (
    ClassifiedPath,
    PathSegment,
    analyze_path_terrain,
    compute_path_waypoints,
    compute_path_waypoints_with_status,
    find_nearest_walkable_point,
)
from cs2_timing.geometry.visibility import (
    OrientedLOSResult,
    SmokeVolume,
    check_oriented_3d_los,
    compute_sightline_opportunity_cost,
    find_first_los_along_path,
    has_player_los,
)

__all__ = [
    "ClassifiedPath",
    "MapContext",
    "OrientedLOSResult",
    "PathSegment",
    "SmokeVolume",
    "analyze_path_terrain",
    "check_oriented_3d_los",
    "clear_map_cache",
    "compute_path_waypoints",
    "compute_path_waypoints_with_status",
    "compute_sightline_opportunity_cost",
    "find_first_los_along_path",
    "find_nearest_walkable_point",
    "has_player_los",
    "load_map_context",
]

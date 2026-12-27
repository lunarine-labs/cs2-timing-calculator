"""Cached loader for real CS2 NavMesh, 3D BVH collision geometry, Callouts, SCC & Terrain metadata."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from awpy import Callouts, NavMesh, VisibilityChecker
from awpy import data as awpy_data

from cs2_timing.types import Vec3


@dataclass(eq=False)
class MapContext:
    """In-memory handle to a single CS2 map's walkable navmesh, 3D BVH mesh, callouts & topology."""

    map_name: str
    nav: NavMesh
    vis: VisibilityChecker
    callouts: Callouts
    area_ids: np.ndarray            # shape [M], int64
    centroids: np.ndarray           # shape [M, 3], float64
    area_sizes: np.ndarray          # shape [M], float64
    area_id_to_idx: dict[int, int]
    area_callouts: list[str]        # length M, cached callout name per nav area
    strategic_indices: np.ndarray   # ~80 well-spaced strategic area indices for sightline coverage
    # Phase 5 Map Infrastructure metadata
    main_scc_mask: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    playable_start_mask: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    area_topology_class: list[str] = field(default_factory=list)
    area_has_ladder: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    area_crouch_ceiling: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    ladder_connected_pairs: frozenset[tuple[int, int]] = field(default_factory=frozenset)
    main_scc_ratio: float = 1.0
    visibility_state: str = "default"

    def area_centroid(self, area_id: int) -> Vec3 | None:
        idx = self.area_id_to_idx.get(int(area_id))
        if idx is None:
            return None
        c = self.centroids[idx]
        return (float(c[0]), float(c[1]), float(c[2]))

    def place_name(self, pos: Vec3) -> str:
        try:
            name = self.callouts.place_name(pos)
            if name:
                return str(name)
        except Exception:
            pass
        idx = self.nearest_area_index(pos, require_main_scc=True)
        return self.area_callouts[idx] if idx is not None else "Unknown"

    def nearest_area_index(
        self,
        pos: Vec3,
        require_main_scc: bool = False,
        allow_one_way_start: bool = False,
    ) -> int | None:
        if len(self.centroids) == 0:
            return None
        p = np.asarray(pos, dtype=np.float64)
        # Weight Z more heavily so multi-level maps (Nuke / Mirage Palace / Overpass) match the right floor
        diff = self.centroids - p
        dist2 = diff[:, 0] ** 2 + diff[:, 1] ** 2 + 4.0 * (diff[:, 2] ** 2)
        if allow_one_way_start and len(self.playable_start_mask) == len(dist2) and bool(np.any(self.playable_start_mask)):
            dist2 = np.where(self.playable_start_mask, dist2, np.inf)
        elif require_main_scc and len(self.main_scc_mask) == len(dist2) and bool(np.any(self.main_scc_mask)):
            dist2 = np.where(self.main_scc_mask, dist2, np.inf)
        return int(np.argmin(dist2))

    def sample_walkable_point(self, rng: np.random.Generator, min_area_size: float = 400.0) -> tuple[Vec3, str]:
        mask = self.area_sizes >= min_area_size
        if len(self.main_scc_mask) == len(mask) and bool(np.any(self.main_scc_mask)):
            mask = mask & self.main_scc_mask
        pool = np.nonzero(mask)[0]
        if len(pool) == 0:
            pool = np.nonzero(self.main_scc_mask)[0] if bool(np.any(self.main_scc_mask)) else np.arange(len(self.centroids))
        idx = int(rng.choice(pool))
        c = self.centroids[idx]
        return (float(c[0]), float(c[1]), float(c[2])), self.area_callouts[idx]


def _select_strategic_anchors(
    centroids: np.ndarray,
    area_sizes: np.ndarray,
    main_scc_mask: np.ndarray,
    k: int = 80,
) -> np.ndarray:
    """Farthest-point sampling over large reachable walkable areas to represent map-wide sightlines."""
    n = len(centroids)
    if n <= k:
        return np.arange(n, dtype=np.int64)
    size_thr = np.percentile(area_sizes, 35)
    candidates = np.nonzero((area_sizes >= size_thr) & main_scc_mask)[0]
    if len(candidates) < k:
        candidates = np.nonzero(main_scc_mask)[0] if int(main_scc_mask.sum()) >= k else np.arange(n)
    pts = centroids[candidates]
    chosen = [int(candidates[0])]
    min_d2 = np.full(len(candidates), np.inf, dtype=np.float64)
    for _ in range(k - 1):
        last = centroids[chosen[-1]]
        d2 = np.sum((pts - last) ** 2, axis=1)
        min_d2 = np.minimum(min_d2, d2)
        next_local = int(np.argmax(min_d2))
        chosen.append(int(candidates[next_local]))
    return np.asarray(chosen, dtype=np.int64)


def _analyze_nav_topology(
    nav: NavMesh,
    vis: VisibilityChecker,
    area_ids: np.ndarray,
    centroids: np.ndarray,
    area_sizes: np.ndarray,
    area_id_to_idx: dict[int, int],
) -> tuple[np.ndarray, np.ndarray, list[str], np.ndarray, np.ndarray, frozenset[tuple[int, int]]]:
    """Compute main SCC, playable one-way drop starts (e.g. Nuke Silo), special-boost spots, ladders & crouch ceilings."""
    m = len(area_ids)
    aids = area_ids.tolist()
    adj: dict[int, set[int]] = {aid: set() for aid in aids}
    has_ladder = np.zeros(m, dtype=bool)
    ladder_above_map: dict[int, list[int]] = {}
    ladder_below_map: dict[int, list[int]] = {}

    for i, aid in enumerate(aids):
        info = nav.area(aid)
        for nb in info.get("connections", []):
            if nb in adj:
                adj[aid].add(nb)
        la = info.get("ladders_above") or []
        lb = info.get("ladders_below") or []
        if la or lb:
            has_ladder[i] = True
            for lid in la:
                ladder_above_map.setdefault(int(lid), []).append(aid)
            for lid in lb:
                ladder_below_map.setdefault(int(lid), []).append(aid)

    # Link ladder top/bottom areas bidirectionally in topology graph
    ladder_pairs: set[tuple[int, int]] = set()
    for lid, below_ids in ladder_below_map.items():
        for u in below_ids:
            for v in ladder_above_map.get(lid, []):
                adj[u].add(v)
                adj[v].add(u)
                ladder_pairs.add((u, v))
                ladder_pairs.add((v, u))

    # Main SCC containing largest playable nav area
    root = aids[int(np.argmax(area_sizes))]
    fwd = {root}
    q = deque([root])
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in fwd:
                fwd.add(v)
                q.append(v)

    rev: dict[int, list[int]] = {a: [] for a in aids}
    for u, nbs in adj.items():
        for v in nbs:
            rev[v].append(u)
    bwd = {root}
    q = deque([root])
    while q:
        u = q.popleft()
        for v in rev[u]:
            if v not in bwd:
                bwd.add(v)
                q.append(v)

    scc_ids = fwd & bwd
    main_scc_mask = np.array([aid in scc_ids for aid in aids], dtype=bool)
    scc_pts = centroids[main_scc_mask] if bool(np.any(main_scc_mask)) else centroids

    topo_classes: list[str] = []
    playable_start = np.zeros(m, dtype=bool)
    for i, aid in enumerate(aids):
        if aid in scc_ids:
            topo_classes.append("main_scc")
            playable_start[i] = True
        elif aid in bwd and aid not in fwd:
            # Elevated playable ledges/crates/Silo that drop down into main_scc (valid START, boost/jump END!)
            topo_classes.append("one_way_drop_start")
            playable_start[i] = True
        elif aid in fwd and aid not in bwd:
            topo_classes.append("one_way_drop_trap")
        else:
            p = centroids[i]
            dxy = np.hypot(scc_pts[:, 0] - p[0], scc_pts[:, 1] - p[1])
            dz = np.abs(scc_pts[:, 2] - p[2])
            if bool(np.any((dxy <= 140.0) & (dz <= 95.0))):
                topo_classes.append("special_maneuver")
            else:
                topo_classes.append("decorative_oob")

    # Detect forced-crouch ceilings via batched vertical BVH raycast (+10 hu -> +72 hu exact standing hull)
    # Standing CS2 player hull height is 72 hu; crouching hull height is 54 hu.
    starts = [(float(c[0]), float(c[1]), float(c[2]) + 10.0) for c in centroids]
    ends = [(float(c[0]), float(c[1]), float(c[2]) + 72.0) for c in centroids]
    clear_standing = vis.is_visible_many(starts, ends)
    ends_crouch = [(float(c[0]), float(c[1]), float(c[2]) + 48.0) for c in centroids]
    clear_crouch = vis.is_visible_many(starts, ends_crouch)
    crouch_ceiling = np.array([(not bool(cs)) and bool(cc) for cs, cc in zip(clear_standing, clear_crouch)], dtype=bool)

    return main_scc_mask, playable_start, topo_classes, has_ladder, crouch_ceiling, frozenset(ladder_pairs)


def local_assets(map_name: str):
    """Check the archived build before invoking Awpy's download-on-miss loaders."""
    from .engine_visibility import BUILD

    root = awpy_data.AWPY_DATA_DIR / BUILD
    for relative in (f"navs/{map_name}.nav", f"geometry/{map_name}.mesh", "callouts.json",
                     ".navs.zip.done", ".geometry.zip.done"):
        if not (root / relative).is_file():
            raise FileNotFoundError(f"Missing offline map asset {root / relative}. "
                                    f"Use the portable calculator or set AWPY_DATA_DIR to the parent of {BUILD}.")
    return int(BUILD)


@lru_cache(maxsize=12)
def load_map_context(map_name: str) -> MapContext:
    """Load and index a CS2 map's NavMesh, BVH VisibilityChecker, Callouts & topological metadata."""
    version = local_assets(map_name)
    nav = NavMesh(map_name, version=version)
    vis = VisibilityChecker(map_name, version=version)
    callouts = Callouts(map_name, version=version)

    df = nav.areas
    area_ids = df["area_id"].to_numpy().astype(np.int64)
    cx = df["centroid_x"].to_numpy().astype(np.float64)
    cy = df["centroid_y"].to_numpy().astype(np.float64)
    cz = df["centroid_z"].to_numpy().astype(np.float64)
    centroids = np.stack([cx, cy, cz], axis=1)
    area_sizes = df["size"].to_numpy().astype(np.float64)
    area_id_to_idx = {int(aid): i for i, aid in enumerate(area_ids)}

    main_scc_mask, playable_start_mask, area_topology_class, area_has_ladder, area_crouch_ceiling, ladder_pairs = _analyze_nav_topology(
        nav, vis, area_ids, centroids, area_sizes, area_id_to_idx
    )

    area_callouts: list[str] = []
    for i in range(len(centroids)):
        pt = (float(centroids[i, 0]), float(centroids[i, 1]), float(centroids[i, 2]) + 32.0)
        try:
            cname = callouts.place_name(pt) or "OpenArea"
        except Exception:
            cname = "OpenArea"
        area_callouts.append(str(cname))

    strategic_indices = _select_strategic_anchors(centroids, area_sizes, main_scc_mask, k=80)

    return MapContext(
        map_name=map_name,
        nav=nav,
        vis=vis,
        callouts=callouts,
        area_ids=area_ids,
        centroids=centroids,
        area_sizes=area_sizes,
        area_id_to_idx=area_id_to_idx,
        area_callouts=area_callouts,
        strategic_indices=strategic_indices,
        main_scc_mask=main_scc_mask,
        playable_start_mask=playable_start_mask,
        area_topology_class=area_topology_class,
        area_has_ladder=area_has_ladder,
        area_crouch_ceiling=area_crouch_ceiling,
        ladder_connected_pairs=ladder_pairs,
        main_scc_ratio=float(np.mean(main_scc_mask)) if len(main_scc_mask) else 1.0,
    )


def clear_map_cache() -> None:
    from cs2_timing.atlas.planner import clear_route_cache
    from .engine_visibility import with_world, _depths
    with_world.cache_clear()
    _depths.cache_clear()
    clear_route_cache()
    load_map_context.cache_clear()

import asyncio
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Optional

import numpy as np
from vision_agents.core.processors.base_processor import Processor

if TYPE_CHECKING:
    from vision_agents.core import Agent
    from processors.midas_processor import DepthAnalysis, DepthRegion
    from processors.yolo_processor import Detection

from ws_manager import ws_manager

logger = logging.getLogger(__name__)

# Clock-face mapping aligned with mirrored grid labels
# (camera faces outward: left-in-frame = user's right)
CLOCK_DIRECTIONS: dict[str, str] = {
    "center": "12 o'clock",
    "top": "12 o'clock",
    "bottom": "6 o'clock",
    "left": "9 o'clock",
    "right": "3 o'clock",
    "top-left": "10 o'clock",
    "top-right": "2 o'clock",
    "bottom-left": "8 o'clock",
    "bottom-right": "4 o'clock",
}


class ClearanceLevel(Enum):
    CLEAR = "clear"
    CAUTION = "caution"
    BLOCKED = "blocked"


@dataclass
class GridCell:
    """One cell in the 3x3 navigation grid."""

    row: int
    col: int
    label: str
    depth_norm: float
    distance_m: float
    clearance: ClearanceLevel
    objects: list[str] = field(default_factory=list)


@dataclass
class ObjectNavInfo:
    """Navigation-relevant info for a single detected object."""

    name: str
    distance_m: float
    grid_label: str
    grid_row: int
    grid_col: int
    clock_direction: str
    steps: int
    bbox_center_norm: tuple[float, float]


@dataclass
class NavigationState:
    """Fused snapshot of the scene for navigation decisions."""

    grid: list[GridCell]
    objects: list[ObjectNavInfo]
    path_clearance: ClearanceLevel
    best_clear_direction: Optional[str]
    obstacles_in_path: list[str]
    timestamp: float


class SharedSensorState:
    """Thread-safe store for latest outputs from YOLO and MiDaS."""

    def __init__(self):
        self._lock = threading.Lock()
        self.latest_detections: Optional[list] = None
        self.latest_depth_analysis: Optional["DepthAnalysis"] = None
        self.latest_depth_norm_map: Optional[np.ndarray] = None
        self.detections_timestamp: float = 0.0
        self.depth_timestamp: float = 0.0

    def update_detections(self, detections: list, timestamp: Optional[float] = None):
        with self._lock:
            self.latest_detections = detections
            self.detections_timestamp = timestamp or time.monotonic()

    def update_depth(
        self,
        analysis: "DepthAnalysis",
        depth_norm_map: Optional[np.ndarray] = None,
        timestamp: Optional[float] = None,
    ):
        with self._lock:
            self.latest_depth_analysis = analysis
            self.latest_depth_norm_map = depth_norm_map
            self.depth_timestamp = timestamp or time.monotonic()

    def get_snapshot(self):
        with self._lock:
            return (
                self.latest_detections,
                self.latest_depth_analysis,
                self.latest_depth_norm_map,
                self.detections_timestamp,
                self.depth_timestamp,
            )


class NavigationProcessor(Processor):
    """Fuses YOLO + MiDaS data to generate step-by-step navigation guidance."""

    name = "navigation_guidance"

    def __init__(
        self,
        shared_state: SharedSensorState,
        step_length_cm: float = 70.0,
        update_interval: float = 5.0,
    ):
        self._shared_state = shared_state
        self._step_length_m = step_length_cm / 100.0
        self._update_interval = update_interval
        self._agent: Optional["Agent"] = None
        self._last_summary: str = ""
        self._task: Optional[asyncio.Task] = None

    def attach_agent(self, agent: "Agent") -> None:
        self._agent = agent
        self._task = asyncio.create_task(self._run_loop())

    async def _run_loop(self):
        """Periodic loop that fuses sensor data and sends navigation context."""
        while True:
            await asyncio.sleep(self._update_interval)
            try:
                nav_state = self._fuse_data()
                if nav_state is None:
                    continue
                summary = self._generate_navigation_text(nav_state)
                if summary and summary != self._last_summary:
                    self._last_summary = summary
                    asyncio.create_task(
                        ws_manager.broadcast("navigation", {
                            "summary": summary,
                            "path_clearance": nav_state.path_clearance.value,
                            "best_clear_direction": nav_state.best_clear_direction,
                            "obstacles_in_path": nav_state.obstacles_in_path,
                            "objects": [
                                {
                                    "name": o.name,
                                    "distance_m": o.distance_m,
                                    "clock_direction": o.clock_direction,
                                    "steps": o.steps,
                                    "grid_label": o.grid_label,
                                }
                                for o in nav_state.objects
                            ],
                        })
                    )
                    if self._agent is not None:
                        await self._agent.llm.simple_response(
                            f"[Navigation Update — context only] {summary}\n"
                            "IMPORTANT: This is a background context update. "
                            "Do NOT speak unless something has MEANINGFULLY changed "
                            "from what you last told the user (new object, path status "
                            "change, or new hazard). If the scene is essentially the same, "
                            "stay completely silent. Do NOT repeat distances, objects, or "
                            "directions you already mentioned."
                        )
            except Exception:
                logger.debug("Navigation fusion error", exc_info=True)

    def _fuse_data(self) -> Optional[NavigationState]:
        """Read latest sensor data and produce a NavigationState."""
        from processors.midas_processor import MiDaSProcessor

        detections, depth_analysis, depth_map, det_ts, dep_ts = (
            self._shared_state.get_snapshot()
        )
        if depth_analysis is None:
            return None

        # Stale data check (>10s old = skip)
        now = time.monotonic()
        if (now - dep_ts) > 10.0:
            return None

        # Build grid cells with clearance levels
        cells = self._compute_free_space(depth_analysis)

        # Map detected objects onto grid and compute per-object distances
        objects: list[ObjectNavInfo] = []
        if detections:
            for det in detections:
                cx = (det.bbox_norm[0] + det.bbox_norm[2]) / 2
                cy = (det.bbox_norm[1] + det.bbox_norm[3]) / 2

                # Per-object depth: pixel-level if possible, grid fallback
                if depth_map is not None:
                    obj_depth_norm = self._sample_depth_at_bbox(
                        det.bbox_norm, depth_map
                    )
                else:
                    cell = self._get_grid_cell(cx, cy, cells)
                    obj_depth_norm = cell.depth_norm

                distance_m = round(MiDaSProcessor._approx_distance_m(obj_depth_norm) * 2) / 2
                cell = self._get_grid_cell(cx, cy, cells)
                cell.objects.append(det.name)

                steps = max(1, math.ceil(distance_m / self._step_length_m))
                if distance_m < self._step_length_m * 0.5:
                    steps = 0  # within arm's reach

                clock_dir = CLOCK_DIRECTIONS.get(cell.label, "12 o'clock")

                objects.append(
                    ObjectNavInfo(
                        name=det.name,
                        distance_m=distance_m,
                        grid_label=cell.label,
                        grid_row=cell.row,
                        grid_col=cell.col,
                        clock_direction=clock_dir,
                        steps=steps,
                        bbox_center_norm=(cx, cy),
                    )
                )

        # Path assessment
        bottom_center = next(c for c in cells if c.row == 2 and c.col == 1)
        path_cl = self._classify_clearance(bottom_center.depth_norm)
        best_alt = self._find_best_alternative(cells)

        obstacles_in_path: list[str] = []
        for c in cells:
            if c.row == 2 and c.clearance == ClearanceLevel.BLOCKED:
                obstacles_in_path.extend(c.objects)

        return NavigationState(
            grid=cells,
            objects=objects,
            path_clearance=path_cl,
            best_clear_direction=best_alt,
            obstacles_in_path=obstacles_in_path,
            timestamp=now,
        )

    def _compute_free_space(self, depth_analysis: "DepthAnalysis") -> list[GridCell]:
        """Classify each grid cell for walkability."""
        from processors.midas_processor import MiDaSProcessor

        cells: list[GridCell] = []
        for region in depth_analysis.regions:
            distance_m = round(MiDaSProcessor._approx_distance_m(region.mean_depth_norm) * 2) / 2
            clearance = self._classify_clearance(region.mean_depth_norm)
            cells.append(
                GridCell(
                    row=region.row,
                    col=region.col,
                    label=region.label,
                    depth_norm=region.mean_depth_norm,
                    distance_m=distance_m,
                    clearance=clearance,
                )
            )
        return cells

    @staticmethod
    def _classify_clearance(depth_norm: float) -> ClearanceLevel:
        if depth_norm > 0.65:
            return ClearanceLevel.BLOCKED
        if depth_norm > 0.40:
            return ClearanceLevel.CAUTION
        return ClearanceLevel.CLEAR

    def _find_best_alternative(self, cells: list[GridCell]) -> Optional[str]:
        """If forward path is blocked, find the clearest lateral direction."""
        bottom_center = next((c for c in cells if c.row == 2 and c.col == 1), None)
        if bottom_center and bottom_center.clearance == ClearanceLevel.CLEAR:
            return None  # forward is fine

        # Check lateral bottom-row cells (user's left/right)
        laterals = [c for c in cells if c.row == 2 and c.col != 1]
        # Sort by depth_norm ascending = farthest = clearest
        laterals.sort(key=lambda c: c.depth_norm)

        if laterals and laterals[0].clearance != ClearanceLevel.BLOCKED:
            return laterals[0].label

        # Check middle row as step-aside option
        mid_laterals = [c for c in cells if c.row == 1 and c.col != 1]
        mid_laterals.sort(key=lambda c: c.depth_norm)
        if mid_laterals and mid_laterals[0].clearance != ClearanceLevel.BLOCKED:
            return mid_laterals[0].label

        return None

    @staticmethod
    def _sample_depth_at_bbox(
        bbox_norm: tuple[float, float, float, float],
        depth_norm_map: np.ndarray,
    ) -> float:
        """Sample depth at the center of a YOLO bounding box."""
        nx1, ny1, nx2, ny2 = bbox_norm
        cx = (nx1 + nx2) / 2
        cy = (ny1 + ny2) / 2

        h, w = depth_norm_map.shape[:2]

        # Sample a small patch around center for robustness
        patch_h = max(1, int((ny2 - ny1) * h * 0.1))
        patch_w = max(1, int((nx2 - nx1) * w * 0.1))

        center_y = int(cy * h)
        center_x = int(cx * w)

        y1 = max(0, center_y - patch_h // 2)
        y2 = min(h, center_y + patch_h // 2 + 1)
        x1 = max(0, center_x - patch_w // 2)
        x2 = min(w, center_x + patch_w // 2 + 1)

        patch = depth_norm_map[y1:y2, x1:x2]
        return float(patch.mean())

    @staticmethod
    def _get_grid_cell(
        cx_norm: float, cy_norm: float, cells: list[GridCell]
    ) -> GridCell:
        """Map normalized center coordinates to the corresponding grid cell."""
        col = 0 if cx_norm < 0.33 else (2 if cx_norm > 0.66 else 1)
        row = 0 if cy_norm < 0.33 else (2 if cy_norm > 0.66 else 1)
        return next(c for c in cells if c.row == row and c.col == col)

    def _generate_navigation_text(self, nav: NavigationState) -> str:
        parts: list[str] = []

        # 1. Path clearance (safety first)
        if nav.path_clearance == ClearanceLevel.BLOCKED:
            if nav.obstacles_in_path:
                parts.append(
                    f"Path ahead BLOCKED by {', '.join(nav.obstacles_in_path)}."
                )
            else:
                parts.append("Path ahead BLOCKED by an obstacle.")

            if nav.best_clear_direction:
                parts.append(f"Clear space to your {nav.best_clear_direction}.")
        elif nav.path_clearance == ClearanceLevel.CAUTION:
            parts.append("Path ahead partially obstructed, proceed with caution.")

        # 2. Free-space summary (bottom row = immediate walking options)
        bottom_cells = [c for c in nav.grid if c.row == 2]
        clear_dirs = [
            c.label for c in bottom_cells if c.clearance == ClearanceLevel.CLEAR
        ]
        if clear_dirs:
            parts.append(f"Clear walking space: {', '.join(clear_dirs)}.")

        # 3. Per-object navigation info (closest first, max 5)
        sorted_objects = sorted(nav.objects, key=lambda o: o.distance_m)[:5]
        for obj in sorted_objects:
            if obj.steps == 0:
                parts.append(f"{obj.name} within arm's reach at {obj.clock_direction}.")
            else:
                step_word = "step" if obj.steps == 1 else "steps"
                parts.append(
                    f"{obj.name}: ~{obj.distance_m}m at {obj.clock_direction} "
                    f"(~{obj.steps} {step_word})."
                )

        # 4. Obstacles between user and nearest objects
        if len(sorted_objects) >= 2:
            target = sorted_objects[-1]  # farthest of shown objects
            blockers = [
                o
                for o in sorted_objects[:-1]
                if o.distance_m < target.distance_m
                and abs(o.grid_col - target.grid_col) <= 1
                and o.name != target.name
            ]
            if blockers:
                blocker_names = ", ".join(b.name for b in blockers)
                parts.append(f"Note: {blocker_names} between you and {target.name}.")

        return " ".join(parts)

    async def close(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

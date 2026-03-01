import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Optional

import av
import cv2
import numpy as np
import torch
from config import MIDAS_FPS
from vision_agents.core.processors.base_processor import VideoProcessorPublisher
from vision_agents.core.utils.video_track import QueuedVideoTrack
from vision_agents.core.utils.video_forwarder import VideoForwarder

if TYPE_CHECKING:
    from vision_agents.core import Agent

from ws_manager import ws_manager

logger = logging.getLogger(__name__)

# No mirroring: camera faces same direction as user
GRID_LABELS = [
    ["top-left", "top", "top-right"],
    ["left", "center", "right"],
    ["bottom-left", "bottom", "bottom-right"],
]


class DepthRegion:
    """Depth info for one spatial region of the frame."""

    __slots__ = ("label", "row", "col", "mean_depth_norm", "depth_category")

    def __init__(
        self,
        label: str,
        row: int,
        col: int,
        mean_depth_norm: float,
        depth_category: str,
    ):
        self.label = label
        self.row = row
        self.col = col
        self.mean_depth_norm = mean_depth_norm
        self.depth_category = depth_category


class DepthAnalysis:
    """Structured depth analysis for one frame."""

    __slots__ = (
        "regions",
        "closest_region",
        "path_clearance",
        "scene_type",
        "center_depth_category",
    )

    def __init__(
        self,
        regions: list[DepthRegion],
        closest_region: DepthRegion,
        path_clearance: str,
        scene_type: str,
        center_depth_category: str,
    ):
        self.regions = regions
        self.closest_region = closest_region
        self.path_clearance = path_clearance
        self.scene_type = scene_type
        self.center_depth_category = center_depth_category


class MiDaSProcessor(VideoProcessorPublisher):
    """MiDaS depth estimation video processor with structured depth analysis."""

    name = "midas_depth"

    def __init__(
        self,
        model_type: str = "MiDaS_small",
        normalize: bool = True,
        fps: int = MIDAS_FPS,
        colormap: int = cv2.COLORMAP_INFERNO,
        max_workers: int = 4,
        llm_update_interval: float = 5.0,
        shared_state=None,
    ):
        self._shared_state = shared_state
        self.model_type = model_type
        self.normalize = normalize
        self.fps = fps
        self.colormap = colormap
        self._video_forwarder: Optional[VideoForwarder] = None
        self._video_track = QueuedVideoTrack()
        self.executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="midas_processor"
        )
        self._shutdown = False
        self._agent: Optional["Agent"] = None
        self._last_summary: str = ""
        self._llm_update_interval = llm_update_interval
        self._last_llm_update: float = 0.0
        self._load_model()

    def _load_model(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        self.model = torch.hub.load("intel-isl/MiDaS", self.model_type)
        self.model.to(self.device)
        self.model.eval()

        midas_transforms = torch.hub.load("intel-isl/MiDaS", "transforms")
        if self.model_type in ("DPT_Large", "DPT_Hybrid"):
            self.transform = midas_transforms.dpt_transform
        else:
            self.transform = midas_transforms.small_transform

    def attach_agent(self, agent: "Agent") -> None:
        self._agent = agent

    async def process_video(
        self,
        incoming_track,
        participant_id: Optional[str],
        shared_forwarder: Optional[VideoForwarder] = None,
    ):
        self._video_forwarder = (
            shared_forwarder
            if shared_forwarder
            else VideoForwarder(
                incoming_track,
                max_buffer=self.fps,
                fps=self.fps,
                name="midas_forwarder",
            )
        )
        self._video_forwarder.add_frame_handler(
            self._process_and_queue, fps=float(self.fps), name="midas"
        )

    async def _process_and_queue(self, frame: av.VideoFrame):
        result = await self._run_depth_async(frame)
        if result is None:
            return
        video_frame, analysis, depth_norm_map = result
        await self._video_track.add_frame(video_frame)

        if self._shared_state is not None:
            self._shared_state.update_depth(analysis, depth_norm_map)

        summary = self._build_summary(analysis)
        now = time.monotonic()
        cooldown_elapsed = (now - self._last_llm_update) >= self._llm_update_interval
        if summary and cooldown_elapsed and summary != self._last_summary:
            self._last_summary = summary
            self._last_llm_update = now
            asyncio.create_task(
                ws_manager.broadcast(
                    "midas",
                    {
                        "summary": summary,
                        "path_clearance": analysis.path_clearance,
                        "scene_type": analysis.scene_type,
                        "regions": [
                            {
                                "label": r.label,
                                "depth_category": r.depth_category,
                                "distance_m": round(
                                    self._approx_distance_m(r.mean_depth_norm) * 2
                                )
                                / 2,
                            }
                            for r in analysis.regions
                        ],
                    },
                )
            )

    async def _run_depth_async(
        self, frame: av.VideoFrame
    ) -> Optional[tuple[av.VideoFrame, DepthAnalysis, np.ndarray]]:
        try:
            frame_array = frame.to_ndarray(format="rgb24")
            loop = asyncio.get_event_loop()
            depth_colored, analysis, depth_norm = await asyncio.wait_for(
                loop.run_in_executor(self.executor, self._run_depth_sync, frame_array),
                timeout=12.0,
            )
            return (
                av.VideoFrame.from_ndarray(depth_colored, format="rgb24"),
                analysis,
                depth_norm,
            )
        except Exception:
            return None

    def _run_depth_sync(
        self, frame_array: np.ndarray
    ) -> tuple[np.ndarray, DepthAnalysis, np.ndarray]:
        h, w = frame_array.shape[:2]

        input_batch = self.transform(frame_array).to(self.device)

        with torch.no_grad():
            prediction = self.model(input_batch)
            prediction = torch.nn.functional.interpolate(
                prediction.unsqueeze(1),
                size=(h, w),
                mode="bicubic",
                align_corners=False,
            ).squeeze()

        depth_raw = prediction.cpu().numpy()

        # Structured analysis on raw depth (before visualization normalization)
        analysis, depth_norm = self._analyze_depth(depth_raw)

        # Visualization
        if self.normalize:
            depth_vis = (depth_raw - depth_raw.min()) / (
                depth_raw.max() - depth_raw.min() + 1e-8
            )
        else:
            depth_vis = depth_raw
        depth_vis = (depth_vis * 255).astype(np.uint8)
        depth_colored = cv2.applyColorMap(depth_vis, self.colormap)
        depth_colored = cv2.cvtColor(depth_colored, cv2.COLOR_BGR2RGB)

        return depth_colored, analysis, depth_norm

    def _analyze_depth(self, depth_raw: np.ndarray) -> tuple[DepthAnalysis, np.ndarray]:
        # Normalize inverse depth to 0-1 (higher = closer)
        d_min, d_max = depth_raw.min(), depth_raw.max()
        depth_norm = (depth_raw - d_min) / (d_max - d_min + 1e-8)

        h, w = depth_norm.shape
        row_splits = [0, h // 3, 2 * h // 3, h]
        col_splits = [0, w // 3, 2 * w // 3, w]

        regions: list[DepthRegion] = []
        for r in range(3):
            for c in range(3):
                cell = depth_norm[
                    row_splits[r] : row_splits[r + 1],
                    col_splits[c] : col_splits[c + 1],
                ]
                mean_val = float(cell.mean())
                category = self._classify_depth(mean_val)
                regions.append(
                    DepthRegion(
                        label=GRID_LABELS[r][c],
                        row=r,
                        col=c,
                        mean_depth_norm=mean_val,
                        depth_category=category,
                    )
                )

        closest_region = max(regions, key=lambda r: r.mean_depth_norm)

        bottom_center = next(r for r in regions if r.row == 2 and r.col == 1)
        path_clearance = self._classify_path_clearance(bottom_center.mean_depth_norm)

        all_means = [r.mean_depth_norm for r in regions]
        scene_type = self._classify_scene_type(all_means, float(depth_norm.mean()))

        center_region = next(r for r in regions if r.row == 1 and r.col == 1)

        return (
            DepthAnalysis(
                regions=regions,
                closest_region=closest_region,
                path_clearance=path_clearance,
                scene_type=scene_type,
                center_depth_category=center_region.depth_category,
            ),
            depth_norm,
        )

    @staticmethod
    def _classify_depth(norm_val: float) -> str:
        if norm_val > 0.75:
            return "very close"
        if norm_val > 0.50:
            return "near"
        if norm_val > 0.25:
            return "mid-range"
        return "far"

    @staticmethod
    def _classify_path_clearance(bottom_center_depth: float) -> str:
        if bottom_center_depth > 0.65:
            return "blocked"
        if bottom_center_depth > 0.40:
            return "partially blocked"
        return "clear"

    @staticmethod
    def _approx_distance_m(norm_val: float) -> float:
        """Map normalized inverse depth (0-1, higher=closer) to approximate meters."""
        if norm_val > 0.75:
            return 0.3 + (0.75 / norm_val) * 0.2  # ~0.3–0.5m
        if norm_val > 0.50:
            return 0.5 + (0.75 - norm_val) / 0.25 * 1.0  # ~0.5–1.5m
        if norm_val > 0.25:
            return 1.5 + (0.50 - norm_val) / 0.25 * 2.0  # ~1.5–3.5m
        return 3.5 + (0.25 - norm_val) / 0.25 * 3.5  # ~3.5–7m

    @staticmethod
    def _classify_scene_type(region_means: list[float], overall_mean: float) -> str:
        spread = max(region_means) - min(region_means)
        if overall_mean < 0.30 and spread > 0.3:
            return "open"
        if overall_mean > 0.55:
            return "confined"
        return "semi-enclosed"

    def _build_summary(self, analysis: DepthAnalysis) -> str:
        parts: list[str] = []

        if analysis.path_clearance == "blocked":
            parts.append("WARNING: Path ahead is blocked by a nearby obstacle.")
        elif analysis.path_clearance == "partially blocked":
            parts.append("Path ahead partially obstructed.")
        else:
            parts.append("Path ahead is clear.")

        cr = analysis.closest_region
        cr_dist = round(self._approx_distance_m(cr.mean_depth_norm) * 2) / 2
        parts.append(
            f"Closest surface: {cr.depth_category} (~{cr_dist:.1f}m) at {cr.label}."
        )

        parts.append(f"Scene: {analysis.scene_type}.")

        nearby_regions = [
            r
            for r in analysis.regions
            if r.depth_category in ("very close", "near")
            and r is not analysis.closest_region
        ]
        if nearby_regions:
            labels = [
                f"{r.label} ({r.depth_category}, ~{round(self._approx_distance_m(r.mean_depth_norm) * 2) / 2:.1f}m)"
                for r in nearby_regions
            ]
            parts.append("Also close: " + ", ".join(labels) + ".")

        # Include all region distances for step estimation (rounded to 0.5m to reduce noise)
        region_dists = []
        for r in analysis.regions:
            dist = round(self._approx_distance_m(r.mean_depth_norm) * 2) / 2
            region_dists.append(f"{r.label}: ~{dist:.1f}m")
        parts.append("Region distances: " + ", ".join(region_dists) + ".")

        return " ".join(parts)

    def publish_video_track(self):
        return self._video_track

    async def stop_processing(self):
        if self._video_forwarder is not None:
            await self._video_forwarder.remove_frame_handler(self._process_and_queue)
            self._video_forwarder = None

    async def close(self):
        self._shutdown = True
        await self.stop_processing()
        self.executor.shutdown(wait=False)

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Optional

import av
import cv2
import numpy as np
from ultralytics import YOLO
from config import YOLO_FPS
from vision_agents.core.processors.base_processor import VideoProcessorPublisher
from vision_agents.core.utils.video_track import QueuedVideoTrack
from vision_agents.core.utils.video_forwarder import VideoForwarder

if TYPE_CHECKING:
    from vision_agents.core import Agent

from ws_manager import ws_manager

logger = logging.getLogger(__name__)


class Detection:
    """Single YOLO detection with spatial info."""

    __slots__ = ("name", "confidence", "position", "size", "bbox_norm")

    def __init__(
        self,
        name: str,
        confidence: float,
        position: str,
        size: str,
        bbox_norm: tuple[float, float, float, float],
    ):
        self.name = name
        self.confidence = confidence
        self.position = position
        self.size = size
        self.bbox_norm = bbox_norm


class YOLOProcessor(VideoProcessorPublisher):
    """YOLO26n object detection video processor."""

    name = "yolo_detection"

    def __init__(
        self,
        model_path: str = "yolo26n.pt",
        confidence: float = 0.25,
        iou: float = 0.4,
        imgsz: int = 640,
        fps: int = YOLO_FPS,
        max_workers: int = 4,
        llm_update_interval: float = 5.0,
        step_length_cm: float = 70.0,
        shared_state=None,
    ):
        self._shared_state = shared_state
        self.step_length_cm = step_length_cm
        self.confidence = confidence
        self.iou = iou
        self.imgsz = imgsz
        self.fps = fps
        self._video_forwarder: Optional[VideoForwarder] = None
        self._video_track = QueuedVideoTrack()
        self.executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="yolo_processor"
        )
        self._shutdown = False
        self.model = YOLO(model_path)
        self._agent: Optional["Agent"] = None
        self._last_summary: str = ""
        self._llm_update_interval = llm_update_interval
        self._last_llm_update: float = 0.0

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
                name="yolo_forwarder",
            )
        )
        self._video_forwarder.add_frame_handler(
            self._process_and_queue, fps=float(self.fps), name="yolo"
        )

    async def _process_and_queue(self, frame: av.VideoFrame):
        result = await self._run_detection_async(frame)
        if result is None:
            return
        video_frame, detections = result
        await self._video_track.add_frame(video_frame)

        if self._shared_state is not None:
            self._shared_state.update_detections(detections)

        summary = self._build_summary(detections)
        now = time.monotonic()
        cooldown_elapsed = (now - self._last_llm_update) >= self._llm_update_interval
        if summary and cooldown_elapsed and summary != self._last_summary:
            self._last_summary = summary
            self._last_llm_update = now
            asyncio.create_task(
                ws_manager.broadcast(
                    "yolo",
                    {
                        "summary": summary,
                        "detections": [
                            {
                                "name": d.name,
                                "confidence": round(d.confidence, 2),
                                "position": d.position,
                                "size": d.size,
                            }
                            for d in detections
                        ],
                        "count": len(detections),
                    },
                )
            )

    async def _run_detection_async(
        self, frame: av.VideoFrame
    ) -> Optional[tuple[av.VideoFrame, list[Detection]]]:
        try:
            frame_array = frame.to_ndarray(format="rgb24")
            loop = asyncio.get_event_loop()
            result_array, detections = await asyncio.wait_for(
                loop.run_in_executor(
                    self.executor, self._run_detection_sync, frame_array
                ),
                timeout=12.0,
            )
            return av.VideoFrame.from_ndarray(result_array, format="rgb24"), detections
        except Exception:
            return None

    @staticmethod
    def _color_for_class(cls_id: int) -> tuple:
        """Return a distinct BGR color for each class id."""
        rng = np.random.RandomState(cls_id)
        return tuple(int(c) for c in rng.randint(80, 255, size=3))

    @staticmethod
    def _get_position(cx_norm: float, cy_norm: float) -> str:
        """Map normalised center coordinates to a human-readable position."""
        # No mirroring: camera faces same direction as user
        if cx_norm < 0.33:
            h = "left"
        elif cx_norm > 0.66:
            h = "right"
        else:
            h = "center"

        if cy_norm < 0.33:
            v = "top"
        elif cy_norm > 0.66:
            v = "bottom"
        else:
            v = "middle"

        if h == "center" and v == "middle":
            return "center"
        if h == "center":
            return v
        if v == "middle":
            return h
        return f"{v}-{h}"

    @staticmethod
    def _get_size(area_norm: float) -> str:
        """Classify how much of the frame the object occupies."""
        if area_norm > 0.25:
            return "large"
        if area_norm > 0.05:
            return "medium"
        return "small"

    def _build_summary(self, detections: list[Detection]) -> str:
        if not detections:
            return ""

        parts: list[str] = []
        for d in detections:
            parts.append(f"{d.name} ({d.confidence:.0%}, {d.size}, {d.position})")
        return "Detected: " + "; ".join(parts) + "."

    def _run_detection_sync(
        self, frame_array: np.ndarray
    ) -> tuple[np.ndarray, list[Detection]]:
        results = self.model(
            frame_array,
            conf=self.confidence,
            iou=self.iou,
            imgsz=self.imgsz,
            verbose=False,
        )
        annotated = frame_array.copy()
        detections: list[Detection] = []

        for result in results:
            boxes = result.boxes
            if boxes is None:
                continue

            for box in boxes:
                x1, y1, x2, y2 = box.xyxy[0].cpu().numpy().astype(int)
                nx1, ny1, nx2, ny2 = box.xyxyn[0].cpu().numpy()
                conf = float(box.conf[0])
                cls_id = int(box.cls[0])
                obj_name = self.model.names[cls_id]

                cx_norm = (nx1 + nx2) / 2
                cy_norm = (ny1 + ny2) / 2
                area_norm = float((nx2 - nx1) * (ny2 - ny1))

                position = self._get_position(cx_norm, cy_norm)
                size = self._get_size(area_norm)

                detections.append(
                    Detection(
                        name=obj_name,
                        confidence=conf,
                        position=position,
                        size=size,
                        bbox_norm=(float(nx1), float(ny1), float(nx2), float(ny2)),
                    )
                )

                label = f"{obj_name} {conf:.0%}"
                color = self._color_for_class(cls_id)

                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

                (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                cv2.rectangle(
                    annotated, (x1, y1 - th - 8), (x1 + tw + 4, y1), color, -1
                )
                cv2.putText(
                    annotated,
                    label,
                    (x1 + 2, y1 - 4),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 0, 0),
                    1,
                    cv2.LINE_AA,
                )

        return annotated, detections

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

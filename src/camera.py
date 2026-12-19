"""Threaded video capture from IP Webcam (Android or iPhone) or a local webcam,
with OpenCV buffer flushing (zero lag) and automatic reconnection."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Tuple, Union

import cv2
import numpy as np

logger = logging.getLogger("rover.camera")


def _rotate_frame(frame: np.ndarray, angle: int) -> np.ndarray:
    """Rotate frame if the smartphone is mounted sideways or upside down."""
    if angle == 90:
        return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    if angle == 180:
        return cv2.rotate(frame, cv2.ROTATE_180)
    if angle == 270:
        return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return frame


class VideoGrabber:
    """Continuously reads frames in a background thread, retaining only the latest frame.

    This eliminates OpenCV/FFmpeg internal buffer queuing and prevents the typical
    1-2 second latency when reading HTTP MJPEG streams from IP Webcam.
    """

    def __init__(
        self,
        source: Union[str, int],
        width: int = 640,
        height: int = 480,
        rotate: int = 0,
        flip_h: bool = False,
        flip_v: bool = False,
        reconnect_delay: float = 1.5,
        paused: bool = False,
    ) -> None:
        self.source = self._parse_source(source)
        self.width = int(width)
        self.height = int(height)
        self.rotate = int(rotate)
        self.flip_h = bool(flip_h)
        self.flip_v = bool(flip_v)
        self.reconnect_delay = float(reconnect_delay)
        self._paused: bool = bool(paused)

        self._lock = threading.Lock()
        self._frame: Optional[np.ndarray] = None
        self._frame_ts: float = 0.0
        self._connected: bool = False
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def _parse_source(source: Union[str, int]) -> Union[str, int]:
        if isinstance(source, int):
            return source
        s = str(source or "").strip()
        if not s:
            return ""
        if s.isdigit():
            return int(s)
        # User-friendly shortcut: "192.168.0.42:8080" or "192.168.0.42" -> full IP Webcam URL
        if not s.startswith(("http://", "https://", "rtsp://", "/")):
            if ":" not in s:
                s = f"{s}:8080"
            s = f"http://{s}/video"
        elif s.startswith(("http://", "https://")) and s.count("/") == 2:
            s = f"{s}/video"
        return s

    @property
    def is_enabled(self) -> bool:
        return self.source != ""

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> bool:
        """Pause or resume camera capture (paused = zero network polling and zero CPU)."""
        want = bool(paused)
        if want == self._paused:
            if not want and self.is_enabled and (self._thread is None or not self._thread.is_alive()):
                self.start()
            return self._paused
        self._paused = want
        if self._paused:
            self.stop()
            with self._lock:
                self._frame = None
                self._frame_ts = 0.0
            logger.info("Camera paused (source: %s) — network polling stopped", self.source)
        else:
            if self.is_enabled:
                self.start()
            logger.info("Camera resumed (source: %s)", self.source)
        return self._paused

    def set_transform(
        self,
        rotate: Optional[int] = None,
        flip_h: Optional[bool] = None,
        flip_v: Optional[bool] = None,
    ) -> None:
        """Update frame orientation live without reconnecting the camera stream."""
        if rotate is not None:
            r = int(rotate)
            self.rotate = r if r in (0, 90, 180, 270) else 0
        if flip_h is not None:
            self.flip_h = bool(flip_h)
        if flip_v is not None:
            self.flip_v = bool(flip_v)

    def set_source(self, new_source: Union[str, int]) -> Union[str, int]:
        """Hot-switch camera source live (empty string disables capture cleanly)."""
        parsed = self._parse_source(new_source)
        if parsed == self.source and (self._thread is not None and self._thread.is_alive() or not self.is_enabled):
            return self.source
        self.stop()
        with self._lock:
            self._frame = None
            self._frame_ts = 0.0
        self.source = parsed
        if self.is_enabled and not self._paused:
            self.start()
        return self.source

    def start(self) -> None:
        if not self.is_enabled or self._paused:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._capture_loop,
            name=f"VideoGrabber-{self.source}",
            daemon=True,
        )
        self._thread.start()
        logger.info("Video capture thread started (source: %s)", self.source)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._connected = False
        logger.info("Video capture thread stopped")

    def get_frame(self) -> Tuple[Optional[np.ndarray], float]:
        """Return a copy of the latest frame and its monotonic timestamp."""
        with self._lock:
            if self._frame is None:
                return None, 0.0
            return self._frame.copy(), self._frame_ts

    def _open_capture(self) -> Optional[cv2.VideoCapture]:
        if isinstance(self.source, int):
            cap = cv2.VideoCapture(self.source)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        else:
            cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG)
            # Prevent indefinite socket hang if Wi-Fi drops
            if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC"):
                cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 4000)
            if hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC"):
                cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 4000)

        # Keep OpenCV internal buffer as small as possible
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        if not cap.isOpened():
            cap.release()
            return None
        return cap

    def _capture_loop(self) -> None:
        cap: Optional[cv2.VideoCapture] = None
        fail_count = 0
        retry_attempt = 0

        while not self._stop_event.is_set():
            if cap is None:
                cap = self._open_capture()
                if cap is None:
                    self._connected = False
                    retry_attempt += 1
                    # Exponential backoff (1.5s -> 3s -> 6s -> 12s -> 15s max) to avoid spamming dead IPs
                    delay = min(15.0, self.reconnect_delay * (2 ** min(retry_attempt - 1, 3)))
                    if retry_attempt in (1, 3) or retry_attempt % 10 == 0:
                        logger.warning(
                            "Unable to open camera (%s). Retrying in %.1f s (attempt #%d — click Camera OFF to pause).",
                            self.source,
                            delay,
                            retry_attempt,
                        )
                    self._stop_event.wait(delay)
                    continue
                self._connected = True
                fail_count = 0
                retry_attempt = 0
                logger.info("Camera connected: %s", self.source)

            ok, frame = cap.read()
            if not ok or frame is None:
                fail_count += 1
                if fail_count >= 5:
                    logger.warning("Camera stream lost (%s), reconnecting...", self.source)
                    cap.release()
                    cap = None
                    self._connected = False
                    with self._lock:
                        self._frame = None
                    self._stop_event.wait(self.reconnect_delay)
                else:
                    time.sleep(0.02)
                continue

            fail_count = 0
            if self.rotate:
                frame = _rotate_frame(frame, self.rotate)
            if self.flip_h and self.flip_v:
                frame = cv2.flip(frame, -1)
            elif self.flip_h:
                frame = cv2.flip(frame, 1)
            elif self.flip_v:
                frame = cv2.flip(frame, 0)

            # Resize proportionally only if oversized — NEVER stretch portrait into landscape!
            h, w = frame.shape[:2]
            max_target = max(self.width, self.height)
            longest = max(w, h)
            if longest > max_target and longest > 0:
                scale = max_target / float(longest)
                new_w = max(2, int(round(w * scale)))
                new_h = max(2, int(round(h * scale)))
                frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)

            with self._lock:
                self._frame = frame
                self._frame_ts = time.monotonic()

        if cap is not None:
            cap.release()

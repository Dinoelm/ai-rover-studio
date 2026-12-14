"""Local WebSocket bridge (ws://127.0.0.1:8765 / fallback 8785+) and offline HTTP server
(http://127.0.0.1:8766 / fallback 8786+) hosting:
  - /                           -> Built-in Visual Block Web Editor (AI-Rover Studio)
  - /stream.mjpg                -> Live POV HUD MJPEG video stream (YOLO + Custom AI + QR)
  - /api/config                 -> Active WebSocket port, chassis mode, and vision thresholds
  - /api/vision/config          -> POST live confidence threshold updates (AI X-Ray slider)
  - /api/custom_ai/*            -> Teach AI dataset capture, photo upload, training, thumbnails
  - /wedo_ai_extension.js       -> Offline TurboWarp extension (full backward compatibility)
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional, Set

import websockets

logger = logging.getLogger("rover.bridge")

CommandCallback = Callable[[Dict[str, Any]], Awaitable[None]]
DisconnectCallback = Callable[[], Awaitable[None]]
ApiHandler = Callable[[str, Dict[str, Any]], Dict[str, Any]]
ThumbResolver = Callable[[str, str], Optional[Path]]
TtsSynthesizer = Callable[[str, str], Optional[bytes]]
SoundResolver = Callable[[str], Optional[tuple[Path, str]]]


class _FrameStore:
    """Thread-safe container holding the latest JPEG-encoded HUD frame for MJPEG streaming."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._jpeg: Optional[bytes] = None
        self._seq: int = 0
        self._viewers: int = 0

    @property
    def viewer_count(self) -> int:
        with self._cond:
            return self._viewers

    def add_viewer(self) -> None:
        with self._cond:
            self._viewers += 1

    def remove_viewer(self) -> None:
        with self._cond:
            self._viewers = max(0, self._viewers - 1)

    def update(self, jpeg_bytes: bytes) -> None:
        with self._cond:
            self._jpeg = jpeg_bytes
            self._seq += 1
            self._cond.notify_all()

    def wait_next(self, last_seq: int, timeout: float = 1.0) -> tuple[Optional[bytes], int]:
        with self._cond:
            if self._seq == last_seq:
                self._cond.wait(timeout=timeout)
            return self._jpeg, self._seq


def _make_studio_handler(
    editor_dir: Path,
    extension_dir: Optional[Path],
    frame_stores: Dict[str, _FrameStore],
    config_provider: Callable[[], Dict[str, Any]],
    api_get_handler: Optional[Callable[[str], Optional[Dict[str, Any]]]],
    api_post_handler: Optional[ApiHandler],
    thumb_resolver: Optional[ThumbResolver],
    tts_synthesizer: Optional[TtsSynthesizer],
    sound_resolver: Optional[SoundResolver],
    photo_resolver: Optional[Callable[[str], Optional[Path]]] = None,
):
    """Create HTTP handler serving AI-Rover Studio, live MJPEG stream, Teach AI API, and TurboWarp JS."""

    class StudioHTTPHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(editor_dir), **kwargs)

        def end_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            super().end_headers()

        def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(parsed.path)

            if path == "/api/config":
                self._send_json(config_provider())
                return

            if path == "/api/speaker/qr.png":
                # Serve a crisp PNG QR code pointing to the Phone Speaker page on this PC's LAN IP
                cfg = config_provider()
                url = str(cfg.get("speaker_url") or "")
                if url:
                    try:
                        import io
                        import qrcode
                        img = qrcode.make(url, box_size=6, border=2)
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        body = buf.getvalue()
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    except Exception:
                        pass
                self._send_json({"ok": False, "error": "QR generation failed"}, status=500)
                return

            if path.startswith("/api/sounds/file/") and sound_resolver is not None:
                key = path.removeprefix("/api/sounds/file/")
                resolved = sound_resolver(key)
                if resolved is not None:
                    fpath, mime = resolved
                    body = fpath.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self._send_json({"ok": False, "error": "Sound not found"}, status=404)
                return

            if path == "/api/tts" and tts_synthesizer is not None:
                qs = urllib.parse.parse_qs(parsed.query)
                voice = (qs.get("voice", [""])[0] or "").strip().lower()
                text = (qs.get("text", [""])[0] or "").strip()
                res = tts_synthesizer(text, voice)
                if res:
                    audio_bytes, mime = res if isinstance(res, tuple) else (res, "audio/mpeg")
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(audio_bytes)))
                    self.end_headers()
                    self.wfile.write(audio_bytes)
                else:
                    self._send_json({"ok": False, "error": "TTS unavailable"}, status=503)
                return

            if path.startswith("/api/photos/file/") and photo_resolver is not None:
                fname = path.removeprefix("/api/photos/file/")
                qs = urllib.parse.parse_qs(parsed.query)
                photo_path = photo_resolver(fname)
                if photo_path is not None and photo_path.exists():
                    body = photo_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    if qs.get("download", ["0"])[0] == "1":
                        self.send_header("Content-Disposition", f'attachment; filename="{photo_path.name}"')
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self._send_json({"ok": False, "error": "Photo not found"}, status=404)
                return

            if path.startswith("/api/custom_ai/thumb/") and thumb_resolver is not None:
                parts = path.removeprefix("/api/custom_ai/thumb/").split("/", 1)
                if len(parts) == 2:
                    thumb_path = thumb_resolver(parts[0], parts[1])
                    if thumb_path is not None and thumb_path.exists():
                        body = thumb_path.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                self._send_json({"error": "Thumbnail not found"}, status=404)
                return

            if path.startswith("/api/") and api_get_handler is not None:
                try:
                    res = api_get_handler(path)
                    if res is not None:
                        self._send_json(res)
                        return
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return

            if path == "/wedo_ai_extension.js" and extension_dir is not None:
                ext_file = extension_dir / "wedo_ai_extension.js"
                if ext_file.exists():
                    body = ext_file.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

            if path in ("/stream.mjpg", "/stream/cam1.mjpg"):
                self._serve_mjpeg(frame_stores["cam1"])
                return

            if path == "/stream/cam2.mjpg":
                self._serve_mjpeg(frame_stores["cam2"])
                return

            super().do_GET()

        def do_POST(self) -> None:
            path = urllib.parse.unquote(self.path.split("?", 1)[0])
            if not path.startswith("/api/") or api_post_handler is None:
                self._send_json({"ok": False, "error": "Unknown API endpoint"}, status=404)
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                # Cap upload payload to 30 MB
                if length > 30 * 1024 * 1024:
                    self._send_json({"ok": False, "error": "Payload too large (max 30 MB)"}, status=413)
                    return
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw.decode("utf-8")) if raw else {}
                if not isinstance(data, dict):
                    data = {}
            except Exception as exc:
                self._send_json({"ok": False, "error": f"Invalid JSON body: {exc}"}, status=400)
                return

            try:
                result = api_post_handler(path, data)
                self._send_json(result)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                logger.exception("API error on %s", path)
                self._send_json({"ok": False, "error": str(exc)}, status=500)

        def _serve_mjpeg(self, store: _FrameStore) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Pragma", "no-cache")
            self.end_headers()

            store.add_viewer()
            last_seq = -1
            try:
                while True:
                    jpeg, seq = store.wait_next(last_seq, timeout=1.0)
                    if jpeg is None or seq == last_seq:
                        continue
                    last_seq = seq
                    header = (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    )
                    self.wfile.write(header)
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.01)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                store.remove_viewer()

        def log_message(self, format: str, *args) -> None:
            logger.debug("HTTP: " + format, *args)

    return StudioHTTPHandler


class RoverBridge:
    """Manages WebSocket telemetry/commands, AI-Rover Studio web server, Teach AI API, and MJPEG stream."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        ws_port: int = 8765,
        http_port: int = 8766,
        ws_fallback_port: int = 8785,
        http_fallback_port: int = 8786,
        editor_dir: Optional[Path] = None,
        extension_dir: Optional[Path] = None,
        chassis_mode: str = "tank",
        camera_source: str = "",
        extra_config_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        on_command: Optional[CommandCallback] = None,
        on_all_disconnected: Optional[DisconnectCallback] = None,
        on_api_get: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
        on_api_post: Optional[ApiHandler] = None,
        thumb_resolver: Optional[ThumbResolver] = None,
        tts_synthesizer: Optional[TtsSynthesizer] = None,
        sound_resolver: Optional[SoundResolver] = None,
        photo_resolver: Optional[Callable[[str], Optional[Path]]] = None,
    ) -> None:
        self.host = host
        self.ws_port = int(ws_port)
        self.http_port = int(http_port)
        self.ws_fallback_port = int(ws_fallback_port)
        self.http_fallback_port = int(http_fallback_port)
        self.active_ws_port = self.ws_port
        self.active_http_port = self.http_port
        self.editor_dir = editor_dir
        self.extension_dir = extension_dir
        self.chassis_mode = chassis_mode
        self.camera_source = camera_source
        self.extra_config_provider = extra_config_provider
        self.on_command = on_command
        self.on_all_disconnected = on_all_disconnected
        self.on_api_get = on_api_get
        self.on_api_post = on_api_post
        self.thumb_resolver = thumb_resolver
        self.tts_synthesizer = tts_synthesizer
        self.sound_resolver = sound_resolver
        self.photo_resolver = photo_resolver

        self._clients: Set[Any] = set()
        self._speaker_clients: Set[Any] = set()
        self._ws_server: Any = None
        self._http_server: Optional[ThreadingHTTPServer] = None
        self._http_thread: Optional[threading.Thread] = None
        self._frame_stores: Dict[str, _FrameStore] = {
            "cam1": _FrameStore(),
            "cam2": _FrameStore(),
        }

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def speaker_count(self) -> int:
        return len(self._speaker_clients)

    @property
    def has_mjpeg_clients(self) -> bool:
        return self._frame_stores["cam1"].viewer_count > 0

    def has_cam_viewers(self, cam_id: str) -> bool:
        store = self._frame_stores.get(cam_id)
        return store is not None and store.viewer_count > 0

    @property
    def studio_url(self) -> str:
        # Always open browser on 127.0.0.1 locally so Web Audio & Mic permissions (secure context) work!
        local_host = "127.0.0.1" if self.host in ("0.0.0.0", "", "::") else self.host
        return f"http://{local_host}:{self.active_http_port}/"

    def update_hud_jpeg(self, jpeg_bytes: bytes, cam_id: str = "cam1") -> None:
        store = self._frame_stores.get(cam_id)
        if store is not None:
            store.update(jpeg_bytes)

    def _get_public_config(self) -> Dict[str, Any]:
        base = {
            "ws_port": self.active_ws_port,
            "http_port": self.active_http_port,
            "chassis_mode": self.chassis_mode,
            "camera_source": self.camera_source,
        }
        if self.extra_config_provider is not None:
            base.update(self.extra_config_provider())
        return base

    async def start(self) -> None:
        # 1. Start WebSocket server (with automatic fallback if primary port is busy)
        ws_candidates = [self.ws_port]
        for extra in (self.ws_fallback_port, 8795, 8805):
            if extra not in ws_candidates:
                ws_candidates.append(extra)

        last_err: Optional[OSError] = None
        for port in ws_candidates:
            try:
                self._ws_server = await websockets.serve(
                    self._handle_client,
                    self.host,
                    port,
                    ping_interval=20,
                    ping_timeout=20,
                )
                self.active_ws_port = port
                if port != self.ws_port:
                    logger.warning(
                        "Primary WebSocket port %d is busy; using fallback ws://%s:%d",
                        self.ws_port,
                        self.host,
                        port,
                    )
                else:
                    logger.info("WebSocket server listening on ws://%s:%d", self.host, port)
                last_err = None
                break
            except OSError as exc:
                last_err = exc
        if last_err is not None:
            raise last_err

        # 2. Start local HTTP server hosting AI-Rover Studio + MJPEG stream + Teach AI API
        serve_dir = self.editor_dir if (self.editor_dir and self.editor_dir.exists()) else self.extension_dir
        if serve_dir and serve_dir.exists():
            http_candidates = [self.http_port]
            for extra in (self.http_fallback_port, 8796, 8806):
                if extra not in http_candidates:
                    http_candidates.append(extra)

            for port in http_candidates:
                try:
                    handler_cls = _make_studio_handler(
                        editor_dir=serve_dir,
                        extension_dir=self.extension_dir,
                        frame_stores=self._frame_stores,
                        config_provider=self._get_public_config,
                        api_get_handler=self.on_api_get,
                        api_post_handler=self.on_api_post,
                        thumb_resolver=self.thumb_resolver,
                        tts_synthesizer=self.tts_synthesizer,
                        sound_resolver=self.sound_resolver,
                        photo_resolver=self.photo_resolver,
                    )
                    self._http_server = ThreadingHTTPServer((self.host, port), handler_cls)
                    self._http_server.daemon_threads = True
                    self._http_thread = threading.Thread(
                        target=self._http_server.serve_forever,
                        name="StudioHTTPThread",
                        daemon=True,
                    )
                    self._http_thread.start()
                    self.active_http_port = port
                    logger.info("AI-Rover Studio (Visual Block Editor): %s", self.studio_url)
                    logger.info("TurboWarp offline extension URL: http://127.0.0.1:%d/wedo_ai_extension.js", port)
                    break
                except OSError as exc:
                    logger.debug("Local HTTP port %d busy: %s", port, exc)
            if self._http_server is None:
                logger.warning("Local HTTP server not started (ports %s busy)", http_candidates)

    async def stop(self) -> None:
        if self._ws_server is not None:
            self._ws_server.close()
            await self._ws_server.wait_closed()
            self._ws_server = None

        if self._http_server is not None:
            self._http_server.shutdown()
            self._http_server.server_close()
            self._http_server = None

        self._clients.clear()
        self._speaker_clients.clear()
        logger.info("Bridge servers stopped")

    async def broadcast_to_speakers(self, payload: Dict[str, Any]) -> None:
        """Relay TTS, sound effects, or live Walkie-Talkie PCM audio to connected phone speakers."""
        if not self._speaker_clients:
            return
        data = json.dumps(payload, ensure_ascii=False)
        dead = []
        for ws in list(self._speaker_clients):
            try:
                await ws.send(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._speaker_clients.discard(ws)

    async def _handle_client(self, websocket: Any, *args: Any) -> None:
        self._clients.add(websocket)
        logger.info("Scratch client connected (active clients: %d)", len(self._clients))
        try:
            async for message in websocket:
                if not isinstance(message, str):
                    continue
                try:
                    payload = json.loads(message)
                except json.JSONDecodeError:
                    logger.debug("Invalid JSON received from client: %r", message)
                    continue

                if isinstance(payload, dict):
                    cmd = str(payload.get("cmd", "")).strip().lower()
                    if cmd == "register_speaker":
                        self._speaker_clients.add(websocket)
                        logger.info("Phone speaker connected! (speakers: %d)", len(self._speaker_clients))
                        continue
                    if cmd == "speaker_relay":
                        msg_obj = payload.get("payload")
                        if isinstance(msg_obj, dict):
                            await self.broadcast_to_speakers(msg_obj)
                        continue
                    if self.on_command is not None:
                        await self.on_command(payload)
        except websockets.ConnectionClosed:
            pass
        finally:
            self._clients.discard(websocket)
            self._speaker_clients.discard(websocket)
            logger.info("Scratch client disconnected (active clients: %d)", len(self._clients))
            if not self._clients and self.on_all_disconnected is not None:
                await self.on_all_disconnected()

    async def broadcast(self, telemetry: Dict[str, Any]) -> None:
        if not self._clients:
            return
        data = json.dumps(telemetry, ensure_ascii=False)
        dead = []
        for ws in list(self._clients):
            if ws in self._speaker_clients:
                continue
            try:
                await ws.send(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

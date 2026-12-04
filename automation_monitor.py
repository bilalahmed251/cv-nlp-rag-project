"""Background RTSP / video stream monitoring worker for continuous PPE compliance."""
import json
import os
import threading
import cv2
import database
import automation_alerts


def _parse_safe_zones(safe_zone_json: str):
    if not safe_zone_json:
        return None
    parsed = json.loads(safe_zone_json)
    if isinstance(parsed, list) and len(parsed) > 0:
        if isinstance(parsed[0][0], (int, float)):
            return [parsed]
        return parsed
    return None


def process_video_source(
    tenant_id: int,
    source_url: str,
    cv_engine,
    conf_threshold: float = 0.4,
    frame_skip: int = 10,
    safe_zone_json: str = "",
    max_frames: int = None,
    stop_event: threading.Event = None,
    stream_name: str = "stream",
) -> dict:
    """Read frames from an RTSP URL or video file, track workers, log violations, and alert."""
    cap = cv2.VideoCapture(source_url)
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video source: {source_url}")

    safe_zones = _parse_safe_zones(safe_zone_json)
    frames_read = 0
    processed_frames = 0
    new_incident_ids = []

    try:
        while cap.isOpened():
            if stop_event is not None and stop_event.is_set():
                break
            if max_frames is not None and frames_read >= max_frames:
                break

            ret, frame_bgr = cap.read()
            if not ret:
                break
            frames_read += 1

            if frame_skip > 1 and frames_read % frame_skip != 0:
                continue

            _, workers = cv_engine.analyze_live_frame(
                frame_bgr,
                conf_threshold=conf_threshold,
                safe_zones=safe_zones,
            )
            processed_frames += 1

            if workers:
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                for w in workers:
                    new_id = database.process_worker_status(
                        tenant_id=tenant_id,
                        worker_id=w["worker_id"],
                        status=w["status"],
                        frame_rgb=frame_rgb,
                    )
                    if new_id is not None:
                        new_incident_ids.append(new_id)
                        automation_alerts.dispatch_violation_alert(
                            tenant_id=tenant_id,
                            incident_id=new_id,
                            worker_id=w["worker_id"],
                            violation_type=w["status"],
                            source=f"stream:{stream_name}",
                        )

            database.cleanup_ghosts()
    finally:
        cap.release()

    return {
        "frames_read": frames_read,
        "processed_frames": processed_frames,
        "new_incident_ids": new_incident_ids,
    }


class StreamMonitorManager:
    """Manages daemon worker threads polling enabled tenant camera streams."""

    def __init__(self, cv_engine=None):
        self._cv_engine = cv_engine
        self._stop_event = threading.Event()
        self._thread = None

    def set_cv_engine(self, cv_engine):
        self._cv_engine = cv_engine

    def run_once(self) -> int:
        """Process one pass over all enabled camera streams (useful for cron/tests)."""
        if self._cv_engine is None:
            return 0
        streams = database.list_camera_streams(enabled_only=True)
        processed = 0
        max_frames = int(os.getenv("STREAM_POLL_FRAMES", "30"))
        for stream in streams:
            if self._stop_event.is_set():
                break
            try:
                process_video_source(
                    tenant_id=stream["tenant_id"],
                    source_url=stream["source_url"],
                    cv_engine=self._cv_engine,
                    conf_threshold=stream["conf_threshold"],
                    frame_skip=stream["frame_skip"],
                    safe_zone_json=stream["safe_zone_json"],
                    max_frames=max_frames,
                    stop_event=self._stop_event,
                    stream_name=stream["name"],
                )
                database.update_camera_stream_status(stream["id"], last_error="")
                processed += 1
            except Exception as exc:
                database.update_camera_stream_status(stream["id"], last_error=str(exc))
        return processed

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        poll_seconds = float(os.getenv("STREAM_POLL_SECONDS", "15"))
        self._stop_event.clear()

        def _loop():
            while not self._stop_event.wait(poll_seconds):
                try:
                    self.run_once()
                except Exception as exc:
                    print(f"[StreamMonitor Error] {exc}")

        self._thread = threading.Thread(target=_loop, daemon=True, name="stream-monitor")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

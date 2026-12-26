
"""Real-time camera stream monitoring and violation processing."""

import cv2
import json
import os
import threading
import time
from datetime import datetime, timezone

import database
import automation_alerts


def _parse_safe_zones(safe_zone_json):
    """Parse safe-zone configuration safely."""
    if not safe_zone_json:
        return []

    try:
        data = json.loads(safe_zone_json)

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            return data.get("zones", [])

        return []

    except (json.JSONDecodeError, TypeError):
        return []


def process_video_source(
    tenant_id,
    source_url,
    cv_engine,
    conf_threshold=0.4,
    frame_skip=10,
    safe_zone_json="",
    max_frames=None,
    stop_event=None,
    stream_name="stream",
    stream_id=None,
    on_frame=None,
):
    """Process a camera or video source."""

    cap = cv2.VideoCapture(source_url)

    if not cap.isOpened():
        cap.release()
        raise RuntimeError(
            f"Could not open video source: {stream_name}"
        )

    safe_zones = _parse_safe_zones(safe_zone_json)

    frames_read = 0
    processed_frames = 0
    new_incident_ids = []

    frame_skip = max(1, int(frame_skip or 1))

    try:
        while True:

            if stop_event and stop_event.is_set():
                break

            if max_frames is not None and frames_read >= max_frames:
                break

            success, frame_bgr = cap.read()

            if not success:
                break

            frames_read += 1

            if frames_read % frame_skip != 0:
                continue

            annotated_frame, workers = cv_engine.analyze_live_frame(
                frame_bgr,
                conf_threshold=conf_threshold,
                safe_zones=safe_zones,
            )

            processed_frames += 1
            print(
                f"[{stream_name}] Frame {frames_read}: "
                f"Workers detected = {len(workers or [])}"
            )

            if on_frame is not None and annotated_frame is not None:
                try:
                    on_frame(annotated_frame, workers)
                except Exception as frame_error:
                    print(
                        f"[{stream_name}] Frame callback error: "
                        f"{frame_error}"
                    )

            # Convert once for database screenshot storage.
            frame_rgb = cv2.cvtColor(
                annotated_frame,
                cv2.COLOR_BGR2RGB,
            )

            # Process all worker statuses.
            for worker in workers or []:
                try:
                    worker_id = worker.get("worker_id")
                    worker_status = worker.get("status", "")
                    print(
                        f"[{stream_name}] Worker ID: {worker_id} | "
                        f"Status: {worker_status}"
                    )

                    incident_id = database.process_worker_status(
                            tenant_id=tenant_id,
                            worker_id=worker_id,
                            status=worker_status,
                            frame_rgb=frame_rgb,
                            camera_stream_id=stream_id,
                        )
                    print(
                            f"[{stream_name}] Database result: "
                            f"incident_id={incident_id}"
                            )

                    # Send alerts only for newly returned violations.
                    if (
                        incident_id is not None
                        and worker_status.startswith("VIOLATION")
                    ):
                        new_incident_ids.append(incident_id)

                        try:
                            automation_alerts.dispatch_violation_alert(
                                tenant_id=tenant_id,
                                incident_id=incident_id,
                                worker_id=worker_id,
                                violation_type=worker_status,
                                source="camera_stream",
                            )
                        except Exception as alert_error:
                            print(
                                f"[{stream_name}] Alert error: "
                                f"{alert_error}"
                            )

                except Exception as worker_error:
                    print(
                        f"[{stream_name}] Worker processing error: "
                        f"{worker_error}"
                    )

        return {
            "frames_read": frames_read,
            "processed_frames": processed_frames,
            "new_incident_ids": new_incident_ids,
        }

    finally:
        cap.release()


class StreamMonitorManager:

    def __init__(self):
        self.cv_engine = None

        self.stop_event = threading.Event()
        self.thread = None

        # Latest JPEG frame for each camera stream.
        self._latest_frames = {}

        # Protect frame storage from concurrent access.
        self._frames_lock = threading.Lock()

    def set_cv_engine(self, cv_engine):
        self.cv_engine = cv_engine

    def _store_latest_frame(self, stream_id, annotated_frame, workers=None):
        """Encode and store the latest annotated frame."""

        if annotated_frame is None:
            return

        try:
            success, encoded = cv2.imencode(
                ".jpg",
                annotated_frame,
                [int(cv2.IMWRITE_JPEG_QUALITY), 80],
            )

            if not success:
                return

            frame_bytes = encoded.tobytes()

            with self._frames_lock:
                self._latest_frames[str(stream_id)] = {
                    "frame": frame_bytes,
                    "timestamp": datetime.now(
                        timezone.utc
                    ).isoformat(),
                }

        except Exception as error:
            print(
                f"[Stream {stream_id}] Could not store frame: {error}"
            )

    def get_latest_frame(self, stream_id):
        """Return latest JPEG bytes or None."""

        with self._frames_lock:
            item = self._latest_frames.get(str(stream_id))

            if item is None:
                return None

            return item["frame"]

    def get_latest_frame_info(self, stream_id):
        """Return timestamp metadata."""

        with self._frames_lock:
            item = self._latest_frames.get(str(stream_id))

            if item is None:
                return None

            return {
                "timestamp": item["timestamp"],
            }

    def clear_latest_frame(self, stream_id):
        """Remove a stream's stored frame."""

        with self._frames_lock:
            self._latest_frames.pop(str(stream_id), None)

    def run_once(self):

        if self.cv_engine is None:
            print("[StreamMonitor] CV engine is not initialized.")
            return

        streams = database.list_camera_streams(enabled_only=True)

        for stream in streams:

            if self.stop_event.is_set():
                break

            if not stream.get("enabled", True):
                continue

            stream_id = stream.get("id")

            try:
                print(
                    f"[StreamMonitor] Processing: "
                    f"{stream.get('name', stream_id)}"
                )

                def save_frame(frame, workers, current_id=stream_id):
                    self._store_latest_frame(
                        current_id,
                        frame,
                        workers,
                    )

                result = process_video_source(
                    tenant_id=stream["tenant_id"],
                    source_url=stream["source_url"],
                    cv_engine=self.cv_engine,
                    conf_threshold=stream.get(
                        "conf_threshold", 0.4
                    ),
                    frame_skip=stream.get("frame_skip", 10),
                    safe_zone_json=stream.get(
                        "safe_zone_json", ""
                    ),
                    max_frames=int(
                        os.getenv("STREAM_POLL_FRAMES", "30")
                    ),
                    stop_event=self.stop_event,
                    stream_name=stream.get("name", "stream"),
                    stream_id=stream_id,
                    on_frame=save_frame,
                )

                database.update_camera_stream_status(
                    stream_id,
                    last_error="",
                )

                print(
                    f"[StreamMonitor] Completed "
                    f"{stream.get('name', stream_id)}: "
                    f"{result['processed_frames']} frames processed."
                )

            except Exception as error:

                error_message = str(error)

                print(
                    f"[StreamMonitor] Stream {stream_id} error: "
                    f"{error_message}"
                )

                try:
                    database.update_camera_stream_status(
                        stream_id,
                        last_error=error_message,
                    )
                except Exception as db_error:
                    print(
                        f"[StreamMonitor] Could not update stream: "
                        f"{db_error}"
                    )

    def start(self):

        if self.thread and self.thread.is_alive():
            return

        self.stop_event.clear()

        def monitor_loop():

            poll_seconds = max(
                1,
                int(os.getenv("STREAM_POLL_SECONDS", "15")),
            )

            while not self.stop_event.is_set():

                try:
                    self.run_once()

                except Exception as error:
                    print(
                        f"[StreamMonitor] Monitor loop error: {error}"
                    )

                self.stop_event.wait(poll_seconds)

        self.thread = threading.Thread(
            target=monitor_loop,
            daemon=True,
            name="StreamMonitor",
        )

        self.thread.start()

        print("[StreamMonitor] Started.")

    def stop(self):

        self.stop_event.set()

        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)

        print("[StreamMonitor] Stopped.")


# Global manager instance used by api.py

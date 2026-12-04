import cv2
from ultralytics import YOLO
import os, base64, requests
from pathlib import Path

# Single-image inspection keeps weak detections instead of hiding them.
# Detections from IMAGE_CONF_THRESHOLD up to REVIEW_CONF_CUTOFF are labelled
# "(low confidence)"; a weak no-helmet detection becomes a REVIEW item for a
# supervisor instead of silently disappearing. Tune both values on your own
# test set (precision-recall curve) before quoting them to a customer.
IMAGE_CONF_THRESHOLD = 0.25
REVIEW_CONF_CUTOFF = 0.50
LOW_CONFIDENCE_SUFFIX = " (low confidence)"


class CVEngine:
    def __init__(self, model_name="best.pt"):
        path = Path(model_name)
        if not path.is_absolute():
            path = Path(__file__).parent / path
        if not path.is_file():
            raise FileNotFoundError(f"Model not found: {path}")
        self.model = YOLO(str(path))

    def analyze_image(self, image_path, conf_threshold=0.6):
        with open(image_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode("utf-8")

        r = requests.post(
            "https://serverless.roboflow.com/hard-hat-detection-4iltu/10",
            params={"api_key": os.getenv("ROBOFLOW_API_KEY"),
                    "confidence": int(conf_threshold * 100)},
            data=img_b64,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        r.raise_for_status()
        preds = r.json().get("predictions", [])

        labels = {
            "Helmet": ("Worker with Helmet", (0, 180, 0)),
            "NoHelmet": ("Worker WITHOUT Helmet", (0, 0, 255)),
            "Jacket": ("Hi-vis Vest Worn", (0, 180, 0)),
            "NoJacket": ("NO Hi-vis Vest", (0, 140, 255)),
        }

        frame = cv2.imread(image_path)
        detections = []
        for p in preds:
            if p["class"] not in labels:
                continue
            label, color = labels[p["class"]]
            conf = round(p["confidence"] * 100, 2)
            detections.append({"class": p["class"], "object": label, "confidence": conf})

            x1 = int(p["x"] - p["width"] / 2)
            y1 = int(p["y"] - p["height"] / 2)
            x2 = int(p["x"] + p["width"] / 2)
            y2 = int(p["y"] + p["height"] / 2)

            if frame is not None:
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, f"{label} {conf}%", (x1, max(20, y1 - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        # After processing all predictions, return results
        # Return the list of detection dictionaries and the annotated frame (RGB).
        if frame is not None:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return detections, frame

    def analyze_image_local(self, image_path, conf_threshold=IMAGE_CONF_THRESHOLD, safe_zones=None, blur_faces=False):
        """
        Analyze a local image using the YOLO model.
        Supports Geofencing (Safe Zones) and PII Privacy (Face Blurring).
        Detections below REVIEW_CONF_CUTOFF are kept but marked low confidence;
        a weak no-helmet detection is returned as a "REVIEW:" worker.
        Returns detections, workers, and an annotated RGB image.
        """
        import numpy as np
        frame = cv2.imread(image_path)
        if frame is None:
            raise ValueError(f"Cannot read image: {image_path}")
        results = self.model.predict(frame, conf=conf_threshold, imgsz=640, verbose=False)
        detections, workers = self._build_compliance_data(
            results, safe_zones=safe_zones, review_cutoff=REVIEW_CONF_CUTOFF
        )
        rename = {"Jacket": "Hi-vis Vest Worn", "NoJacket": "NO Hi-vis Vest"}
        for d in detections:
            d["object"] = rename.get(d["object"], d["object"])
        self._mark_low_confidence(detections, REVIEW_CONF_CUTOFF)

        # Base annotated frame in BGR
        annotated_bgr = results[0].plot()

        # Render Safe Zones on image with translucent green fill
        if safe_zones:
            overlay = annotated_bgr.copy()
            for zone in safe_zones:
                pts = np.array(zone, dtype=np.int32)
                cv2.fillPoly(overlay, [pts], (0, 180, 0)) # Green fill
                cv2.polylines(annotated_bgr, [pts], isClosed=True, color=(0, 255, 0), thickness=2)
                # Text label
                label_x = max(10, int(pts[:, 0].min()))
                label_y = max(25, int(pts[:, 1].min()) - 8)
                cv2.putText(annotated_bgr, "SAFE REST ZONE (PPE Exempt)", (label_x, label_y),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            cv2.addWeighted(overlay, 0.25, annotated_bgr, 0.75, 0, annotated_bgr)

        # Anonymize faces for PII / Privacy if requested
        if blur_faces:
            for w in workers:
                self.anonymize_worker_face(annotated_bgr, w["box"])

        # Convert BGR to RGB
        annotated_rgb = annotated_bgr[..., ::-1]
        return detections, workers, annotated_rgb

    @staticmethod
    def anonymize_worker_face(frame, box):
        """Blurs the upper head/face region of a worker bounding box for PII compliance."""
        x1, y1, x2, y2 = [int(v) for v in box]
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
        box_h = y2 - y1
        if box_h > 15 and (x2 - x1) > 15:
            face_y2 = min(y2, y1 + int(box_h * 0.35))
            face_roi = frame[y1:face_y2, x1:x2]
            if face_roi.size > 0:
                blurred = cv2.GaussianBlur(face_roi, (25, 25), 15)
                frame[y1:face_y2, x1:x2] = blurred
        return frame

    @staticmethod
    def _mark_low_confidence(detections, review_cutoff):
        """Append '(low confidence)' to detections below the review cutoff (in place)."""
        if review_cutoff is None:
            return detections
        for d in detections:
            if d.get("confidence") is not None and d["confidence"] < review_cutoff * 100:
                if not d["object"].endswith(LOW_CONFIDENCE_SUFFIX):
                    d["object"] += LOW_CONFIDENCE_SUFFIX
        return detections

    @staticmethod
    def _helmet_missing_status(confidence, review_cutoff):
        """VIOLATION for a confident no-helmet detection, REVIEW for a weak one.

        review_cutoff=None keeps the old behaviour (every detection is a violation),
        which the live-stream and video paths still use.
        """
        if review_cutoff is not None and confidence < review_cutoff:
            return "REVIEW: Possible missing helmet (low confidence)"
        return "VIOLATION: Helmet Missing"

    @staticmethod
    def _is_point_in_safe_zone(point, safe_zones):
        """Checks if a 2D (x, y) point is inside any configured safe zone polygon."""
        if not safe_zones:
            return False
        import numpy as np
        px, py = float(point[0]), float(point[1])
        for zone in safe_zones:
            pts = np.array(zone, dtype=np.int32)
            if cv2.pointPolygonTest(pts, (px, py), False) >= 0:
                return True
        return False

    @staticmethod
    def _box_center(box):
        x1, y1, x2, y2 = box
        return (x1 + x2) / 2, (y1 + y2) / 2

    @staticmethod
    def _norm(name):
        """Normalize class names: lowercase and strip special characters."""
        return name.lower().replace("_", "").replace("-", "").replace(" ", "")

    def _find_matching_gear(self, person, gear_items, used_indexes):
        px1, py1, px2, py2 = person["box"]
        upper_body_limit = py1 + (py2 - py1) * 0.55
        person_center_x = (px1 + px2) / 2

        candidates = []
        for index, gear in enumerate(gear_items):
            if index in used_indexes:
                continue
            gear_center_x, gear_center_y = self._box_center(gear["box"])
            if px1 <= gear_center_x <= px2 and py1 <= gear_center_y <= upper_body_limit:
                candidates.append((abs(gear_center_x - person_center_x), index, gear))

        if not candidates:
            return None, None

        _, index, gear = min(candidates, key=lambda candidate: candidate[0])
        return index, gear

    def _build_compliance_data(self, results, safe_zones=None, review_cutoff=None):
        """
        Associate helmet detections with person boxes, evaluate geofenced zones, and compliance.

        review_cutoff (0-1): no-helmet detections below it become "REVIEW:" instead of
        "VIOLATION:". None keeps every no-helmet detection a violation (stream/video paths).
        """
        detections_list = []
        persons = []
        helmets = []
        no_helmets = []

        if len(results) == 0:
            return [], []

        for box in results[0].boxes:
            class_id = int(box.cls[0])
            confidence = float(box.conf[0])
            class_name = self.model.names[class_id]
            
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            track_id = int(box.id[0]) if box.id is not None else None
            det_info = {
                "class": class_name,
                "conf": confidence,
                "box": (x1, y1, x2, y2),
                "track_id": track_id,
            }
            
            key = class_name.lower().replace("_", "").replace("-", "").replace(" ", "")
            if key == "person":
                persons.append(det_info)
            elif key == "helmet":
                helmets.append(det_info)
            elif key == "nohelmet":
                no_helmets.append(det_info)
            else:
                detections_list.append({"object": class_name, "confidence": round(confidence * 100, 2)})

        workers = []
        used_helmets = set()
        used_no_helmets = set()

        if persons:
            for worker_number, person in enumerate(persons, start=1):
                no_helmet_index, no_helmet = self._find_matching_gear(
                    person, no_helmets, used_no_helmets
                )
                helmet_index, helmet = self._find_matching_gear(person, helmets, used_helmets)

                px1, py1, px2, py2 = person["box"]
                worker_foot_pos = ((px1 + px2) / 2, py2)
                is_safe = self._is_point_in_safe_zone(worker_foot_pos, safe_zones)
                zone_label = "SAFE_ZONE" if is_safe else "DANGER_ZONE"

                worker_id = person["track_id"] if person["track_id"] is not None else worker_number
                worker = {
                    "worker_id": worker_id,
                    "person_confidence": round(person["conf"] * 100, 2),
                    "box": person["box"],
                    "zone": zone_label,
                }

                if no_helmet:
                    used_no_helmets.add(no_helmet_index)
                    if is_safe:
                        worker.update({
                            "status": "COMPLIANT: Safe Zone Exemption",
                            "equipment_confidence": round(no_helmet["conf"] * 100, 2),
                        })
                    else:
                        worker.update({
                            "status": self._helmet_missing_status(no_helmet["conf"], review_cutoff),
                            "equipment_confidence": round(no_helmet["conf"] * 100, 2),
                        })
                elif helmet:
                    used_helmets.add(helmet_index)
                    worker.update({
                        "status": "COMPLIANT: Helmet Detected",
                        "equipment_confidence": round(helmet["conf"] * 100, 2),
                    })
                else:
                    worker.update({
                        "status": "UNKNOWN: Helmet Not Verified",
                        "equipment_confidence": None,
                    })

                workers.append(worker)
                detections_list.append({
                    "object": f"Worker {worker_id} - {worker['status']}",
                    "confidence": worker["equipment_confidence"] or worker["person_confidence"],
                })
        else:
            for idx, h in enumerate(helmets, start=1):
                detections_list.append({"object": "Worker with Helmet", "confidence": round(h["conf"] * 100, 2)})
                h_pos = ((h["box"][0] + h["box"][2]) / 2, h["box"][3])
                is_safe = self._is_point_in_safe_zone(h_pos, safe_zones)
                workers.append({
                    "worker_id": h.get("track_id") or f"H{idx}",
                    "status": "COMPLIANT: Helmet Detected",
                    "equipment_confidence": round(h["conf"] * 100, 2),
                    "box": h["box"],
                    "zone": "SAFE_ZONE" if is_safe else "DANGER_ZONE"
                })
            for idx, nh in enumerate(no_helmets, start=1):
                nh_pos = ((nh["box"][0] + nh["box"][2]) / 2, nh["box"][3])
                is_safe = self._is_point_in_safe_zone(nh_pos, safe_zones)
                if is_safe:
                    status = "COMPLIANT: Safe Zone Exemption"
                    detections_list.append({"object": "Worker WITHOUT Helmet (Safe Zone Exemption)", "confidence": round(nh["conf"] * 100, 2)})
                else:
                    status = self._helmet_missing_status(nh["conf"], review_cutoff)
                    label = (
                        "Worker WITHOUT Helmet"
                        if status.startswith("VIOLATION")
                        else "Possible Worker WITHOUT Helmet"
                    )
                    detections_list.append({"object": label, "confidence": round(nh["conf"] * 100, 2)})

                workers.append({
                    "worker_id": nh.get("track_id") or f"NH{idx}",
                    "status": status,
                    "equipment_confidence": round(nh["conf"] * 100, 2),
                    "box": nh["box"],
                    "zone": "SAFE_ZONE" if is_safe else "DANGER_ZONE"
                })
                
        return detections_list, workers

    def _parse_and_associate_detections(self, results):
        detections, _ = self._build_compliance_data(results)
        return detections

    def analyze_live_frame(self, frame_bgr, conf_threshold=0.45, safe_zones=None):
        """Track workers in one webcam frame and return an annotated frame plus PPE status."""
        results = self.model.track(
            frame_bgr,
            conf=conf_threshold,
            persist=True,
            tracker="bytetrack.yaml",
            verbose=False,
        )
        annotated_frame = results[0].plot() if results else frame_bgr.copy()
        _, workers = self._build_compliance_data(results, safe_zones=safe_zones)

        for worker in workers:
            x1, y1, _, _ = map(int, worker["box"])
            is_violation = worker["status"].startswith("VIOLATION")
            color = (0, 0, 255) if is_violation else (0, 180, 0)
            label = f"Worker {worker['worker_id']}: {worker['status'].split(': ', 1)[-1]}"
            cv2.putText(
                annotated_frame,
                label,
                (x1, max(25, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )

        return annotated_frame, workers

    def analyze_video(self, video_path, conf_threshold=0.15, frame_skip=5):
        """
        Reads a video file frame-by-frame, runs object detection, and yields 
        the annotated RGB frame along with cumulative detections.
        """
        print(f"Analyzing video {video_path} with confidence threshold {conf_threshold}...")
        cap = cv2.VideoCapture(video_path)
        
        if not cap.isOpened():
            print(f"Error: Could not open video {video_path}")
            return
            
        cumulative_detections_map = {}
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        frame_count = 0
        
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
                
            frame_count += 1
            if frame_count % frame_skip != 0:
                continue
                
            h, w = frame.shape[:2]
            if w > 640:
                scale = 640 / w
                frame = cv2.resize(frame, (640, int(h * scale)))

            results = self.model.track(
                frame, 
                conf=conf_threshold, 
                persist=True, 
                tracker="bytetrack.yaml", 
                verbose=False
            )
            
            annotated_frame_rgb = None
            workers = []
            if len(results) > 0:
                annotated_frame_bgr = results[0].plot()
                annotated_frame_rgb = annotated_frame_bgr[..., ::-1]
                
                current_dets, workers = self._build_compliance_data(results)
                for det in current_dets:
                    cumulative_detections_map[det["object"]] = det
                    
            current_detections = list(cumulative_detections_map.values())
            progress = min(1.0, frame_count / total_frames) if total_frames > 0 else 0.0
            
            yield annotated_frame_rgb, current_detections, workers, progress
            
        cap.release()

if __name__ == "__main__":
    engine = CVEngine()
    print("\n--- Testing CV Engine ---")
    results, img = engine.analyze_image("test_worker_sample.png")
    print(f"Found {len(results)} objects:")
    for r in results:
        print(f"- {r['object']}: {r['confidence']}%")

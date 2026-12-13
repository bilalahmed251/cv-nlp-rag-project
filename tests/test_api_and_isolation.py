"""Automated pytest suite for JWT auth, tenant isolation, alerts, reports, RAG upload, and stream monitoring."""
import base64
import io
import os
import sys
from pathlib import Path
import numpy as np
import cv2
import pytest
from fastapi.testclient import TestClient

# Ensure project root is importable
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-key-at-least-32-characters-long!")
os.environ["SKIP_AI_STARTUP"] = "1"
os.environ["DISABLE_BACKGROUND_WORKERS"] = "1"

import api
import auth
import automation_alerts
import automation_monitor
import automation_reports
import database


class StubCVEngine:
    """Fast deterministic CV stub returning a violation for tests."""

    def analyze_image_local(self, image_path, safe_zones=None, blur_faces=False):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        detections = [{"object": "Worker WITHOUT Helmet", "confidence": 96.5}]
        workers = [
            {
                "worker_id": "NH1",
                "status": "VIOLATION: Helmet Missing",
                "equipment_confidence": 96.5,
                "box": [10, 10, 40, 40],
                "zone": "DANGER_ZONE",
            }
        ]
        return detections, workers, frame

    def analyze_live_frame(self, frame_bgr, conf_threshold=0.45, safe_zones=None):
        workers = [
            {
                "worker_id": 101,
                "status": "VIOLATION: Helmet Missing",
                "equipment_confidence": 92.0,
                "box": [5, 5, 30, 30],
                "zone": "DANGER_ZONE",
            }
        ]
        return frame_bgr, workers


class StubRAGEngine:
    """In-memory tenant-aware RAG stub verifying tenant isolation on policy uploads."""

    def __init__(self, policy_folder: str):
        self.policy_folder = policy_folder
        self.docs = [(0, "Global rule: Safety helmets are mandatory in active zones.")]

    def add_document(self, file_path: str, tenant_id: int = None):
        content = Path(file_path).read_text(encoding="utf-8")
        if not content.strip():
            return False
        self.docs.append((tenant_id if tenant_id is not None else 0, content))
        return True

    def query_policies(self, user_query: str, top_k: int = 4, tenant_id: int = None) -> str:
        allowed = {0}
        if tenant_id is not None:
            allowed.add(int(tenant_id))
        matching = [text for tid, text in self.docs if tid in allowed]
        return "\n\n".join(matching[:top_k])



class StubNLPEngine:
    """Deterministic NLP stub avoiding external Gemini network calls during pytest."""

    client = None

    def analyze_compliance(self, user_query: str, detections: list, policy_context: str) -> str:
        return f"VERDICT: VIOLATION DETECTED | Query={user_query} | Context={policy_context}"

    def run_safety_agent(self, user_query: str, tenant_id: int, tool_functions: dict) -> str:
        policy_context = tool_functions["search_safety_policy"](user_query)
        return f"Safety Agent Response | Query={user_query} | Context={policy_context}"



@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    """Set up an isolated SQLite DB, screenshot dir, and stubbed engines per test."""
    db_file = tmp_path / "test_incidents.db"
    screenshots_dir = tmp_path / "screenshots"
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    monkeypatch.setattr(database, "VIOLATIONS_DIR", str(screenshots_dir))
    database.active_incidents.clear()
    database.init_db()

    # Seed Tenant 1 user and Tenant 2 + user
    conn = database.get_db_connection()
    conn.execute(
        "INSERT INTO tenants (id, company_name, status) VALUES (2, 'Beta Builders', 'ACTIVE')"
    )
    pw_hash = auth.hash_password("StrongTestPass123!")
    conn.execute(
        "INSERT INTO users (id, tenant_id, email, password_hash, role) VALUES (1, 1, 'alpha@example.com', ?, 'admin')",
        (pw_hash,),
    )
    conn.execute(
        "INSERT INTO users (id, tenant_id, email, password_hash, role) VALUES (2, 2, 'beta@example.com', ?, 'admin')",
        (pw_hash,),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(api, "cv_engine", StubCVEngine())
    monkeypatch.setattr(api, "rag_engine", StubRAGEngine(str(policy_dir)))
    monkeypatch.setattr(api, "nlp_engine", StubNLPEngine())

    with TestClient(api.app) as client:
        yield {
            "client": client,
            "tmp_path": tmp_path,
            "token_a": auth.create_access_token(1),
            "token_b": auth.create_access_token(2),
        }


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_requests_rejected(isolated_env):
    client = isolated_env["client"]
    protected_gets = [
        "/api/logs",
        "/api/reviews/pending",
        "/api/automation/alerts/settings",
        "/api/automation/alerts/logs",
        "/api/automation/reports",
        "/api/automation/streams",
    ]
    for path in protected_gets:
        assert client.get(path).status_code == 401

    assert client.post("/api/automation/reports/generate", json={"hours": 24}).status_code == 401


def test_login_and_invalid_credentials(isolated_env):
    client = isolated_env["client"]
    ok = client.post(
        "/api/auth/login",
        json={"email": "alpha@example.com", "password": "StrongTestPass123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]

    bad = client.post(
        "/api/auth/login",
        json={"email": "alpha@example.com", "password": "WrongPassword123!"},
    )
    assert bad.status_code == 401


def test_tenant_isolation_logs_reviews_and_audit(isolated_env):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    headers_b = _auth_header(isolated_env["token_b"])

    # Create a tiny valid PNG in memory and analyze as Tenant A
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".png", img)
    res_analyze = client.post(
        "/api/analyze",
        headers=headers_a,
        files={"file": ("site.png", io.BytesIO(buf.tobytes()), "image/png")},
        data={"user_query": "Is helmet required?"},
    )
    assert res_analyze.status_code == 200
    inc_ids = res_analyze.json()["incident_ids"]
    assert len(inc_ids) == 1
    inc_id = inc_ids[0]

    # Tenant A sees the incident; Tenant B sees zero incidents
    logs_a = client.get("/api/logs", headers=headers_a).json()
    logs_b = client.get("/api/logs", headers=headers_b).json()
    assert logs_a["total"] == 1
    assert logs_b["total"] == 0

    pending_b = client.get("/api/reviews/pending", headers=headers_b).json()
    assert pending_b["total_pending"] == 0

    # Tenant B cannot review Tenant A's incident
    cross_review = client.post(
        f"/api/reviews/{inc_id}",
        headers=headers_b,
        json={"status": "CONFIRMED_VIOLATION", "reviewer_notes": "Cross-tenant attempt"},
    )
    assert cross_review.status_code == 404

    # Tenant A reviews its own incident -> reviewed_by and reviewed_at stored
    ok_review = client.post(
        f"/api/reviews/{inc_id}",
        headers=headers_a,
        json={"status": "CONFIRMED_VIOLATION", "reviewer_notes": "Verified by Alpha"},
    )
    assert ok_review.status_code == 200

    conn = database.get_db_connection()
    row = conn.execute(
        "SELECT review_status, reviewed_by, reviewed_at FROM continuous_incidents_v2 WHERE id = ?",
        (inc_id,),
    ).fetchone()
    conn.close()
    assert row[0] == "CONFIRMED_VIOLATION"
    assert row[1] == 1
    assert row[2] is not None


def test_realtime_alerts_and_cooldown(isolated_env, monkeypatch):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    headers_b = _auth_header(isolated_env["token_b"])

    sent_payloads = []

    class DummyResponse:
        status_code = 200
        text = "ok"

    def fake_post(url, json=None, timeout=5):
        sent_payloads.append((url, json))
        return DummyResponse()

    monkeypatch.setattr(automation_alerts.requests, "post", fake_post)

    # Configure Tenant A webhook with 300s cooldown
    upd = client.put(
        "/api/automation/alerts/settings",
        headers=headers_a,
        json={
            "webhook_url": "https://hooks.example.test/alpha",
            "alert_email": "",
            "cooldown_seconds": 300,
            "enabled": True,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["webhook_url"] == "https://hooks.example.test/alpha"

    # Tenant B cannot see Tenant A's alert settings
    b_settings = client.get("/api/automation/alerts/settings", headers=headers_b).json()["data"]
    assert b_settings["webhook_url"] == ""

    # Trigger /api/analyze twice -> 1st sends webhook, 2nd suppressed by cooldown
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".png", img)
    for _ in range(2):
        res = client.post(
            "/api/analyze",
            headers=headers_a,
            files={"file": ("site.png", io.BytesIO(buf.tobytes()), "image/png")},
        )
        assert res.status_code == 200

    assert len(sent_payloads) == 1
    logs = client.get("/api/automation/alerts/logs", headers=headers_a).json()["data"]
    statuses = {entry["status"] for entry in logs}
    assert "SENT" in statuses
    assert "SKIPPED_COOLDOWN" in statuses


def test_automated_compliance_reports_and_scheduler(isolated_env):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    headers_b = _auth_header(isolated_env["token_b"])

    database.log_static_incident(
        tenant_id=1,
        worker_id="W7",
        status="VIOLATION: Helmet Missing",
        frame_rgb=np.zeros((24, 24, 3), dtype=np.uint8),
    )

    gen = client.post(
        "/api/automation/reports/generate",
        headers=headers_a,
        json={"hours": 24, "notify": False},
    )
    assert gen.status_code == 200
    report = gen.json()["data"]
    assert report["total_incidents"] == 1
    assert report["pending_reviews"] == 1
    assert "Automated Safety Compliance Summary" in report["summary_markdown"]

    # Tenant B does not see Tenant A's reports
    assert client.get("/api/automation/reports", headers=headers_a).json()["total"] == 1
    assert client.get("/api/automation/reports", headers=headers_b).json()["total"] == 0

    # Scheduled cycle generates reports for both active tenants
    count = automation_reports.run_scheduled_cycle(nlp_engine=None, hours=24)
    assert count == 2
    assert client.get("/api/automation/reports", headers=headers_b).json()["total"] == 1


def test_multitenant_policy_upload_isolation(isolated_env):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    headers_b = _auth_header(isolated_env["token_b"])

    policy_bytes = b"ALPHA_EXCLUSIVE_RULE: Blue vests required in Sector 9."
    up = client.post(
        "/api/policies/upload",
        headers=headers_a,
        files={"file": ("alpha_rules.txt", io.BytesIO(policy_bytes), "text/plain")},
    )
    assert up.status_code == 200
    assert up.json()["indexed"] is True

    ask_a = client.post(
        "/api/ask-agent",
        headers=headers_a,
        json={"user_query": "Sector 9 rules?", "cv_detections": []},
    )
    ask_b = client.post(
        "/api/ask-agent",
        headers=headers_b,
        json={"user_query": "Sector 9 rules?", "cv_detections": []},
    )

    assert "ALPHA_EXCLUSIVE_RULE" in ask_a.json()["report"]
    assert "ALPHA_EXCLUSIVE_RULE" not in ask_b.json()["report"]


def test_camera_stream_crud_and_video_monitor(isolated_env):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    headers_b = _auth_header(isolated_env["token_b"])

    # Create a tiny local MP4/AVI video file for OpenCV to read
    video_path = isolated_env["tmp_path"] / "test_cam.avi"
    writer = cv2.VideoWriter(
        str(video_path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        10.0,
        (64, 64),
    )
    for _ in range(4):
        writer.write(np.zeros((64, 64, 3), dtype=np.uint8))
    writer.release()

    created = client.post(
        "/api/automation/streams",
        headers=headers_a,
        json={
            "name": "Gate Cam 1",
            "source_url": str(video_path),
            "conf_threshold": 0.4,
            "frame_skip": 2,
            "enabled": True,
        },
    )
    assert created.status_code == 200
    stream_id = created.json()["data"]["id"]

    # Tenant B cannot toggle or delete Tenant A's stream
    assert (
        client.post(
            f"/api/automation/streams/{stream_id}/toggle",
            headers=headers_b,
            json={"enabled": False},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/automation/streams/{stream_id}", headers=headers_b).status_code == 404

    # Run stream monitor one pass
    manager = automation_monitor.StreamMonitorManager(cv_engine=StubCVEngine())
    processed = manager.run_once()
    assert processed == 1

    logs_a = client.get("/api/logs", headers=headers_a).json()
    assert logs_a["total"] >= 1

    # Tenant A toggles and deletes its stream cleanly
    assert (
        client.post(
            f"/api/automation/streams/{stream_id}/toggle",
            headers=headers_a,
            json={"enabled": False},
        ).status_code
        == 200
    )
    assert client.delete(f"/api/automation/streams/{stream_id}", headers=headers_a).status_code == 200


def test_get_incident_details_tenant_isolation(isolated_env):
    # Create an incident for Tenant 1
    import numpy as np

    incident_id = database.log_static_incident(
        tenant_id=1,
        worker_id="W_TEST",
        status="VIOLATION: Helmet Missing",
        frame_rgb=np.zeros((24, 24, 3), dtype=np.uint8)
    )

    # Tenant 1 can retrieve its own incident
    incident_a = database.get_incident_details(1, incident_id)

    assert incident_a is not None
    assert incident_a["id"] == incident_id
    assert incident_a["tenant_id"] == 1
    assert incident_a["worker_id"] == "W_TEST"

    # Tenant 2 cannot retrieve Tenant 1's incident
    incident_b = database.get_incident_details(2, incident_id)

    assert incident_b is None

    # Invalid incident ID returns None
    missing = database.get_incident_details(1, 999999)

    assert missing is None

class ReviewCVEngine:
    """Stub returning one weak (REVIEW tier) no-helmet worker."""

    def analyze_image_local(self, image_path, safe_zones=None, blur_faces=False):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        detections = [
            {"object": "Possible Worker WITHOUT Helmet (low confidence)", "confidence": 31.0}
        ]
        workers = [
            {
                "worker_id": "NH1",
                "status": "REVIEW: Possible missing helmet (low confidence)",
                "equipment_confidence": 31.0,
                "box": [10, 10, 40, 40],
                "zone": "DANGER_ZONE",
            }
        ]
        return detections, workers, frame


def _tiny_png() -> bytes:
    _, buf = cv2.imencode(".png", np.zeros((32, 32, 3), dtype=np.uint8))
    return buf.tobytes()


def test_analyze_returns_annotated_image(isolated_env):
    client = isolated_env["client"]
    res = client.post(
        "/api/analyze",
        headers=_auth_header(isolated_env["token_a"]),
        files={"file": ("site.png", io.BytesIO(_tiny_png()), "image/png")},
    )
    assert res.status_code == 200
    uri = res.json()["annotated_image"]
    assert uri.startswith("data:image/jpeg;base64,")
    raw = base64.b64decode(uri.split(",", 1)[1])
    decoded = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape[:2] == (64, 64)


def test_review_tier_is_queued_for_supervisor_but_sends_no_alert(isolated_env, monkeypatch):
    client = isolated_env["client"]
    headers_a = _auth_header(isolated_env["token_a"])
    monkeypatch.setattr(api, "cv_engine", ReviewCVEngine())

    sent_payloads = []

    class DummyResponse:
        status_code = 200
        text = "ok"

    def fake_post(url, json=None, timeout=5):
        sent_payloads.append((url, json))
        return DummyResponse()

    monkeypatch.setattr(automation_alerts.requests, "post", fake_post)
    client.put(
        "/api/automation/alerts/settings",
        headers=headers_a,
        json={
            "webhook_url": "https://hooks.example.test/alpha",
            "alert_email": "",
            "cooldown_seconds": 0,
            "enabled": True,
        },
    )

    res = client.post(
        "/api/analyze",
        headers=headers_a,
        files={"file": ("site.png", io.BytesIO(_tiny_png()), "image/png")},
    )
    assert res.status_code == 200
    assert len(res.json()["incident_ids"]) == 1

    pending = client.get("/api/reviews/pending", headers=headers_a).json()
    assert pending["total_pending"] == 1
    assert pending["data"][0]["violation_type"].startswith("REVIEW")
    assert sent_payloads == []  # weak detections wait in the queue, nobody is paged

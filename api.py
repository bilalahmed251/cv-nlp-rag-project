
from dotenv import load_dotenv
load_dotenv()

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
    Response,
)
from fastapi.middleware.cors import CORSMiddleware

import base64
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

import cv2
import json
from pydantic import BaseModel

import auth
import automation_alerts
import automation_monitor
import automation_reports
import database

from cv_engine import CVEngine
from nlp_engine import NLPEngine
from rag_engine import RAGEngine


ALLOWED = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ALLOWED_POLICY_EXT = {".pdf", ".txt"}

# Worker statuses that are logged to the supervisor review queue.
LOGGED_STATUS_PREFIXES = ("VIOLATION", "REVIEW")
ALERT_STATUS_PREFIX = "VIOLATION"


def frame_to_data_uri(
    frame_rgb,
    max_width: int = 1280,
    quality: int = 80
) -> Optional[str]:
    """Encode an annotated RGB frame as a JPEG data URI."""

    if frame_rgb is None:
        return None

    height, width = frame_rgb.shape[:2]

    if width > max_width:
        scale = max_width / width
        frame_rgb = cv2.resize(
            frame_rgb,
            (max_width, int(height * scale))
        )

    ok, buf = cv2.imencode(
        ".jpg",
        frame_rgb[..., ::-1],
        [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    )

    if not ok:
        return None

    return (
        "data:image/jpeg;base64,"
        + base64.b64encode(buf.tobytes()).decode("ascii")
    )


cv_engine = None
nlp_engine = None
rag_engine = None

report_scheduler = automation_reports.ReportScheduler()
stream_monitor = automation_monitor.StreamMonitorManager()


class AgentRequest(BaseModel):
    user_query: str
    cv_detections: list


class ReviewRequest(BaseModel):
    status: str
    reviewer_notes: str = ""


class AlertSettingsRequest(BaseModel):
    webhook_url: str = ""
    alert_email: str = ""
    cooldown_seconds: int = 300
    enabled: bool = True


class ReportGenerateRequest(BaseModel):
    hours: int = 24
    notify: bool = False


class CameraStreamCreateRequest(BaseModel):
    name: str
    source_url: str
    conf_threshold: float = 0.4
    frame_skip: int = 10
    safe_zone_json: str = ""
    enabled: bool = True


class CameraStreamToggleRequest(BaseModel):
    enabled: bool


app = FastAPI(
    title="AI Visual Compliance API",
    version="1.0"
)


# ---------- Authentication endpoints ----------

class LoginRequest(BaseModel):
    email: str
    password: str
class CreateFirstUserRequest(BaseModel):
    email: str
    password: str

@app.post("/api/auth/register-first-user")
def register_first_user(request: CreateFirstUserRequest):
    email = request.email.strip().lower()

    if not email or len(request.password) < 12:
        raise HTTPException(
            status_code=400,
            detail="Valid email and password of at least 12 characters required."
        )

    conn = database.get_db_connection()
    try:
        existing = conn.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        if existing > 0:
            raise HTTPException(
                status_code=403,
                detail="First user has already been created."
            )

        password_hash = auth.hash_password(request.password)

        conn.execute(
            """
            INSERT INTO users (tenant_id, email, password_hash, role)
            VALUES (1, ?, ?, 'Safety Officer')
            """,
            (email, password_hash)
        )
        conn.commit()

        return {"message": "First user created successfully."}

    finally:
        conn.close()

@app.post("/api/auth/login")
def login(request: LoginRequest):
    """Authenticate user and return JWT access token."""

    email = request.email.strip().lower()

    conn = database.get_db_connection()

    try:
        user = conn.execute(
            """
            SELECT
                users.id,
                users.password_hash,
                tenants.status
            FROM users
            JOIN tenants
                ON tenants.id = users.tenant_id
            WHERE LOWER(users.email) = ?
            """,
            (email,),
        ).fetchone()

    finally:
        conn.close()

    if user is None or user[2] != "ACTIVE":
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password."
        )

    if not auth.verify_password(request.password, user[1]):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password."
        )

    token = auth.create_access_token(user[0])

    return {
        "access_token": token,
        "token_type": "bearer"
    }


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event():

    database.init_db()

    global cv_engine, nlp_engine, rag_engine

    if os.getenv("SKIP_AI_STARTUP") != "1":

        print("Loading AI Engines...")

        try:
            cv_engine = CVEngine(model_name="best.pt")

        except Exception as e:
            print(
                f"[Warning] Failed to load custom model "
                f"'best.pt': {e}. Falling back to default model."
            )

            cv_engine = CVEngine()

        nlp_engine = NLPEngine()
        rag_engine = RAGEngine()

    if os.getenv("DISABLE_BACKGROUND_WORKERS") != "1":

        report_scheduler._nlp_engine = nlp_engine
        report_scheduler.start()

        stream_monitor.set_cv_engine(cv_engine)
        stream_monitor.start()


@app.on_event("shutdown")
def shutdown_event():

    report_scheduler.stop()
    stream_monitor.stop()


@app.get("/")
def read_root():

    return {
        "message": "Welcome to AI Visual Compliance Backend API! 🚀"
    }


@app.get("/api/logs")
def get_incident_logs(
    current_user: dict = Depends(auth.get_current_user)
):
    """Return incident logs belonging only to the authenticated tenant."""

    tenant_id = current_user["tenant_id"]

    df = database.get_recent_logs(
        tenant_id=tenant_id,
        limit=10
    )

    df = df.astype(object).where(df.notna(), None)

    logs_list = df.to_dict(orient="records")

    return {
        "status": "success",
        "total": len(logs_list),
        "data": logs_list
    }


@app.post("/api/analyze")
def analyze(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user_query: str = Form(
        "Is this worker compliant with the safety policy?"
    ),
    safe_zone_json: str = Form(None),
    blur_faces: bool = Form(False),
    current_user: dict = Depends(auth.get_current_user)
):

    suffix = Path(file.filename or "").suffix.lower()

    if suffix not in ALLOWED:
        raise HTTPException(
            400,
            "Upload a JPG, PNG, BMP or WEBP image."
        )

    safe_zones = None

    if safe_zone_json:

        try:
            parsed = json.loads(safe_zone_json)

            if isinstance(parsed, list) and len(parsed) > 0:

                if isinstance(parsed[0][0], (int, float)):
                    safe_zones = [parsed]
                else:
                    safe_zones = parsed

        except Exception as e:
            raise HTTPException(
                400,
                f"Invalid safe_zone_json format: {e}"
            )

    tmp = tempfile.NamedTemporaryFile(
        delete=False,
        suffix=suffix
    )

    try:

        with tmp:
            shutil.copyfileobj(file.file, tmp)

        detections, workers, frame = cv_engine.analyze_image_local(
            tmp.name,
            safe_zones=safe_zones,
            blur_faces=blur_faces
        )

    except ValueError as e:
        raise HTTPException(400, str(e))

    finally:
        os.unlink(tmp.name)

    policy_context = rag_engine.query_policies(
        user_query,
        top_k=4,
        tenant_id=current_user["tenant_id"]
    )

    report = nlp_engine.analyze_compliance(
        user_query,
        detections,
        policy_context
    )

    logged_violations = []

    for w in workers:

        if w["status"].startswith(LOGGED_STATUS_PREFIXES):

            inc_id = database.log_static_incident(
                tenant_id=current_user["tenant_id"],
                worker_id=w["worker_id"],
                status=w["status"],
                frame_rgb=frame,
            )

            logged_violations.append({
                "incident_id": inc_id,
                "worker_id": w["worker_id"],
                "status": w["status"],
            })

    incident_ids = [
        v["incident_id"]
        for v in logged_violations
    ]

    alert_items = [
        v for v in logged_violations
        if v["status"].startswith(ALERT_STATUS_PREFIX)
    ]

    if alert_items:

        background_tasks.add_task(
            automation_alerts.dispatch_batch_alerts,
            current_user["tenant_id"],
            alert_items,
            "api:/api/analyze",
        )

    return {
        "status": "success",
        "filename": file.filename,
        "detections": detections,
        "workers": workers,
        "report": report,
        "incident_ids": incident_ids,
        "annotated_image": frame_to_data_uri(frame)
    }


@app.get("/api/reviews/pending")
def get_pending_reviews(
    current_user: dict = Depends(auth.get_current_user)
):
    """Return incidents awaiting supervisor review."""

    tenant_id = current_user["tenant_id"]

    pending = database.get_pending_reviews(
        tenant_id=tenant_id,
        limit=50
    )

    return {
        "status": "success",
        "total_pending": len(pending),
        "data": pending
    }


@app.post("/api/reviews/{incident_id}")
def review_incident(
    incident_id: int,
    req: ReviewRequest,
    current_user: dict = Depends(auth.get_current_user)
):

    valid_statuses = {
        "CONFIRMED_VIOLATION",
        "DISMISSED_FALSE_ALARM"
    }

    if req.status not in valid_statuses:
        raise HTTPException(
            400,
            f"Invalid status. Must be one of: {valid_statuses}"
        )

    updated = database.update_incident_review(
        tenant_id=current_user["tenant_id"],
        incident_id=incident_id,
        review_status=req.status,
        reviewer_notes=req.reviewer_notes,
        reviewed_by=current_user["id"]
    )

    if not updated:
        raise HTTPException(
            404,
            f"Incident {incident_id} not found."
        )

    return {
        "status": "success",
        "incident_id": incident_id,
        "review_status": req.status
    }


def search_safety_policy_tool(
    query: str,
    tenant_id: int
) -> str:

    return rag_engine.query_policies(
        user_query=query,
        top_k=4,
        tenant_id=tenant_id
    )


def get_pending_reviews_tool(tenant_id: int) -> list:

    pending = database.get_pending_reviews(
        tenant_id=tenant_id,
        limit=50
    )

    allowed_fields = (
        "id",
        "worker_id",
        "violation_type",
        "started_at",
        "last_seen_at",
        "ended_at",
        "duration_seconds",
        "incident_state",
        "review_status",
    )

    return [
        {
            field: incident.get(field)
            for field in allowed_fields
        }
        for incident in pending
    ]


def get_incident_details_tool(
    tenant_id: int,
    incident_id: int
):

    incident = database.get_incident_details(
        tenant_id=tenant_id,
        incident_id=incident_id
    )

    if incident is None:
        return {"error": "Incident not found."}

    allowed_fields = (
        "id",
        "worker_id",
        "violation_type",
        "started_at",
        "last_seen_at",
        "ended_at",
        "duration_seconds",
        "incident_state",
        "review_status",
    )

    return {
        field: incident.get(field)
        for field in allowed_fields
    }



@app.post("/api/ask-agent")
def ask_agent(
    request: AgentRequest,
    current_user: dict = Depends(auth.get_current_user)
):
    tenant_id = current_user["tenant_id"]

    # Retrieve policy context for the authenticated tenant.
    retrieved_context = rag_engine.query_policies(
        request.user_query,
        top_k=4,
        tenant_id=tenant_id
    )

    tool_functions = {
        "get_incident_details": lambda incident_id: (
            get_incident_details_tool(
                tenant_id,
                incident_id
            )
        ),

        "search_safety_policy": lambda query: (
            search_safety_policy_tool(
                query,
                tenant_id
            )
        ),

        "get_pending_reviews": lambda: (
            get_pending_reviews_tool(tenant_id)
        )
    }

    report = nlp_engine.run_safety_agent(
        user_query=request.user_query,
        tenant_id=tenant_id,
        tool_functions=tool_functions,
        policy_context=retrieved_context
    )

    return {
        "status": "success",
        "report": report,
        "retrieved_context": retrieved_context
    }


# ---------- Automation Endpoints ----------

@app.get("/api/automation/alerts/settings")
def get_tenant_alert_settings(
    current_user: dict = Depends(auth.get_current_user)
):

    return {
        "status": "success",
        "data": database.get_alert_settings(
            current_user["tenant_id"]
        ),
    }


@app.put("/api/automation/alerts/settings")
def update_tenant_alert_settings(
    req: AlertSettingsRequest,
    current_user: dict = Depends(auth.get_current_user),
):

    if req.cooldown_seconds < 0:
        raise HTTPException(
            400,
            "cooldown_seconds must be >= 0."
        )

    updated = database.upsert_alert_settings(
        tenant_id=current_user["tenant_id"],
        webhook_url=req.webhook_url,
        alert_email=req.alert_email,
        cooldown_seconds=req.cooldown_seconds,
        enabled=req.enabled,
    )

    return {
        "status": "success",
        "data": updated
    }


@app.get("/api/automation/alerts/logs")
def get_tenant_alert_logs(
    current_user: dict = Depends(auth.get_current_user)
):

    logs = database.get_recent_alert_logs(
        current_user["tenant_id"],
        limit=50
    )

    return {
        "status": "success",
        "total": len(logs),
        "data": logs
    }


@app.post("/api/automation/reports/generate")
def generate_compliance_report(
    req: ReportGenerateRequest,
    current_user: dict = Depends(auth.get_current_user),
):

    if req.hours < 1 or req.hours > 720:
        raise HTTPException(
            400,
            "hours must be between 1 and 720."
        )

    report = automation_reports.generate_tenant_report(
        tenant_id=current_user["tenant_id"],
        hours=req.hours,
        nlp_engine=nlp_engine,
        notify=req.notify,
    )

    return {
        "status": "success",
        "data": report
    }


@app.get("/api/automation/reports")
def list_compliance_reports(
    current_user: dict = Depends(auth.get_current_user)
):

    reports = database.get_recent_reports(
        current_user["tenant_id"],
        limit=20
    )

    return {
        "status": "success",
        "total": len(reports),
        "data": reports
    }


@app.post("/api/policies/upload")
def upload_tenant_policy(
    file: UploadFile = File(...),
    current_user: dict = Depends(auth.get_current_user),
):

    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()

    if suffix not in ALLOWED_POLICY_EXT:
        raise HTTPException(
            400,
            "Upload a .pdf or .txt policy document."
        )

    tenant_id = current_user["tenant_id"]

    base_dir = Path(
        getattr(
            rag_engine,
            "policy_folder",
            Path("data") / "policies"
        )
    )

    tenant_dir = base_dir / f"tenant_{tenant_id}"
    tenant_dir.mkdir(parents=True, exist_ok=True)

    target_path = tenant_dir / filename

    with open(target_path, "wb") as out:
        shutil.copyfileobj(file.file, out)

    indexed = rag_engine.add_document(
        str(target_path),
        tenant_id=tenant_id
    )

    if not indexed:
        raise HTTPException(
            400,
            "Could not parse or index the uploaded policy document."
        )

    return {
        "status": "success",
        "tenant_id": tenant_id,
        "filename": filename,
        "indexed": True,
    }


@app.get("/api/automation/streams")
def get_tenant_camera_streams(
    current_user: dict = Depends(auth.get_current_user)
):

    streams = database.list_camera_streams(
        tenant_id=current_user["tenant_id"]
    )

    return {
        "status": "success",
        "total": len(streams),
        "data": streams
    }


# ---------- NEW: Latest camera frame endpoint ----------

@app.get("/api/automation/streams/{stream_id}/frame")
def get_camera_stream_frame(
    stream_id: int,
    current_user: dict = Depends(auth.get_current_user),
):
    """Return latest annotated JPEG frame for a tenant-owned camera."""

    tenant_id = current_user["tenant_id"]

    # Verify camera ownership before exposing its frame.
    streams = database.list_camera_streams(
        tenant_id=tenant_id
    )

    stream = next(
        (
            item for item in streams
            if int(item.get("id", -1)) == stream_id
        ),
        None,
    )

    if stream is None:
        raise HTTPException(
            status_code=404,
            detail="Camera stream not found."
        )

    frame_bytes = stream_monitor.get_latest_frame(stream_id)

    if frame_bytes is None:
        raise HTTPException(
            status_code=404,
            detail="No processed camera frame available yet."
        )

    return Response(
        content=frame_bytes,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store"
        },
    )


@app.post("/api/automation/streams")
def add_tenant_camera_stream(
    req: CameraStreamCreateRequest,
    current_user: dict = Depends(auth.get_current_user),
):

    if not req.name.strip() or not req.source_url.strip():
        raise HTTPException(
            400,
            "name and source_url are required."
        )

    if req.frame_skip < 1:
        raise HTTPException(
            400,
            "frame_skip must be >= 1."
        )

    if req.safe_zone_json:
        try:
            automation_monitor._parse_safe_zones(
                req.safe_zone_json
            )
        except Exception as exc:
            raise HTTPException(
                400,
                f"Invalid safe_zone_json: {exc}"
            )

    stream = database.create_camera_stream(
        tenant_id=current_user["tenant_id"],
        name=req.name,
        source_url=req.source_url,
        conf_threshold=req.conf_threshold,
        frame_skip=req.frame_skip,
        safe_zone_json=req.safe_zone_json,
        enabled=req.enabled,
    )

    return {
        "status": "success",
        "data": stream
    }


@app.post("/api/automation/streams/{stream_id}/toggle")
def toggle_tenant_camera_stream(
    stream_id: int,
    req: CameraStreamToggleRequest,
    current_user: dict = Depends(auth.get_current_user),
):

    updated = database.set_camera_stream_enabled(
        tenant_id=current_user["tenant_id"],
        stream_id=stream_id,
        enabled=req.enabled,
    )

    if not updated:
        raise HTTPException(
            404,
            f"Stream {stream_id} not found."
        )

    if not req.enabled:
        stream_monitor.clear_latest_frame(stream_id)

    return {
        "status": "success",
        "stream_id": stream_id,
        "enabled": req.enabled
    }


@app.delete("/api/automation/streams/{stream_id}")
def delete_tenant_camera_stream(
    stream_id: int,
    current_user: dict = Depends(auth.get_current_user),
):

    deleted = database.delete_camera_stream(
        tenant_id=current_user["tenant_id"],
        stream_id=stream_id,
    )

    if not deleted:
        raise HTTPException(
            404,
            f"Stream {stream_id} not found."
        )

    stream_monitor.clear_latest_frame(stream_id)

    return {
        "status": "success",
        "stream_id": stream_id
    }

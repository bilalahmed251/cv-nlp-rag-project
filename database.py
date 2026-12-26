import sqlite3
import os
import cv2
import pandas as pd
from datetime import datetime
import time

DB_PATH = "incidents.db"
VIOLATIONS_DIR = "violations_screenshots"

# CONFIGURABLE GRACE PERIOD ALIGNED WITH BYTETRACK
# ByteTrack default track_buffer is 30 frames. It keeps a lost ID in memory for this duration.
# By aligning our grace period with this buffer, we ensure the incident remains OPEN 
# exactly as long as ByteTrack is still trying to recover the track.
TRACK_BUFFER_FRAMES = 30
VIDEO_FPS = 30 # Default assumed FPS
GRACE_PERIOD_SECONDS = TRACK_BUFFER_FRAMES / VIDEO_FPS # e.g., 1.0 seconds
# In-memory dictionary to track active violations
# Format: { "1_VIOLATION: Helmet Missing": {"db_id": 1, "start_epoch": ..., "last_seen_epoch": ..., "worker_id": 1} }
active_incidents = {}

def get_db_connection():
    """Create a SQLite connection with foreign-key enforcement enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """Creates folders, core tenant/user/incident tables, and automation tables."""
    os.makedirs(VIOLATIONS_DIR, exist_ok=True)
    conn = get_db_connection()
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS tenants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL UNIQUE,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL DEFAULT 'ACTIVE'
        )
    ''')
    c.execute('''
        INSERT OR IGNORE INTO tenants (id, company_name)
        VALUES (1, 'Demo Construction Company')
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT,
            role TEXT NOT NULL DEFAULT 'Safety Officer',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS continuous_incidents_v2 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id INTEGER DEFAULT 1 REFERENCES tenants(id),
            worker_id INTEGER,
            violation_type TEXT,
            started_at DATETIME,
            last_seen_at DATETIME,
            ended_at DATETIME,
            duration_seconds INTEGER,
            incident_state TEXT,
            screenshot_path TEXT,
            review_status TEXT DEFAULT 'PENDING_REVIEW',
            reviewer_notes TEXT,
            reviewed_at DATETIME,
            reviewed_by INTEGER REFERENCES users(id)
        )
    ''')
    # Column migration for existing tables
    c.execute("PRAGMA table_info(continuous_incidents_v2)")
    existing_cols = [col[1] for col in c.fetchall()]
    if 'tenant_id' not in existing_cols:
        c.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN tenant_id INTEGER DEFAULT 1 REFERENCES tenants(id)")
    if 'review_status' not in existing_cols:
        c.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN review_status TEXT DEFAULT 'PENDING_REVIEW'")
    if 'reviewer_notes' not in existing_cols:
        c.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN reviewer_notes TEXT")
    if 'reviewed_at' not in existing_cols:
        c.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN reviewed_at DATETIME")
    if 'reviewed_by' not in existing_cols:
        c.execute("ALTER TABLE continuous_incidents_v2 ADD COLUMN reviewed_by INTEGER REFERENCES users(id)")
    if 'camera_stream_id' not in existing_cols:
        c.execute(
        "ALTER TABLE continuous_incidents_v2 "
        "ADD COLUMN camera_stream_id INTEGER"
    )

    # Automation tables
    c.execute('''
        CREATE TABLE IF NOT EXISTS tenant_alert_settings (
            tenant_id INTEGER PRIMARY KEY REFERENCES tenants(id),
            webhook_url TEXT DEFAULT '',
            alert_email TEXT DEFAULT '',
            cooldown_seconds INTEGER NOT NULL DEFAULT 300,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS alert_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            incident_id INTEGER,
            worker_id TEXT,
            violation_type TEXT,
            channel TEXT NOT NULL,
            destination TEXT,
            status TEXT NOT NULL,
            error_message TEXT DEFAULT '',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS compliance_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            period_hours INTEGER NOT NULL DEFAULT 24,
            total_incidents INTEGER NOT NULL DEFAULT 0,
            confirmed_violations INTEGER NOT NULL DEFAULT 0,
            pending_reviews INTEGER NOT NULL DEFAULT 0,
            dismissed_alarms INTEGER NOT NULL DEFAULT 0,
            summary_markdown TEXT NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS camera_streams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id),
            name TEXT NOT NULL,
            source_url TEXT NOT NULL,
            conf_threshold REAL NOT NULL DEFAULT 0.4,
            frame_skip INTEGER NOT NULL DEFAULT 10,
            safe_zone_json TEXT DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1,
            last_run_at DATETIME,
            last_error TEXT DEFAULT '',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()


def process_worker_status(
    tenant_id: int,
    worker_id,
    status,
    frame_rgb,
    camera_stream_id=None
):
    """
    Track incidents separately by tenant, camera stream and worker.
    REVIEW/UNKNOWN statuses do not close an existing violation.
    """

    current_time = time.time()
    is_violation = str(status).startswith("VIOLATION")
    is_compliant = str(status).startswith("COMPLIANT")

    incident_key = (
        f"{tenant_id}_{camera_stream_id}_{worker_id}_{status}"
    )

    conn = get_db_connection()

    try:
        if is_violation:
            row = conn.execute(
                """
                SELECT id, started_at, last_seen_at
                FROM continuous_incidents_v2
                WHERE tenant_id = ?
                  AND camera_stream_id IS ?
                  AND worker_id = ?
                  AND violation_type = ?
                  AND incident_state = 'OPEN'
                ORDER BY id DESC
                LIMIT 1
                """,
                (
                    tenant_id,
                    camera_stream_id,
                    worker_id,
                    status
                )
            ).fetchone()

            if row:
                db_id, started_at, last_seen_at = row

                now_str = datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                )

                conn.execute(
                    """
                    UPDATE continuous_incidents_v2
                    SET last_seen_at = ?
                    WHERE id = ?
                      AND tenant_id = ?
                    """,
                    (now_str, db_id, tenant_id)
                )
                conn.commit()

                try:
                    start_epoch = datetime.strptime(
                        started_at,
                        "%Y-%m-%d %H:%M:%S"
                    ).timestamp()
                except (ValueError, TypeError):
                    start_epoch = current_time

                active_incidents[incident_key] = {
                    "db_id": db_id,
                    "tenant_id": tenant_id,
                    "camera_stream_id": camera_stream_id,
                    "start_epoch": start_epoch,
                    "last_seen_epoch": current_time,
                    "worker_id": worker_id
                }

                return None

            os.makedirs(VIOLATIONS_DIR, exist_ok=True)

            timestamp_str = datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )

            filename = (
                f"tenant_{tenant_id}_"
                f"camera_{camera_stream_id}_"
                f"worker_{worker_id}_{timestamp_str}.jpg"
            )

            filepath = os.path.join(
                VIOLATIONS_DIR,
                filename
            )

            frame_bgr = cv2.cvtColor(
                frame_rgb,
                cv2.COLOR_RGB2BGR
            )

            cv2.imwrite(filepath, frame_bgr)

            now_str = datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            cur = conn.execute(
                """
                INSERT INTO continuous_incidents_v2 (
                    tenant_id,
                    worker_id,
                    violation_type,
                    started_at,
                    last_seen_at,
                    incident_state,
                    screenshot_path,
                    camera_stream_id
                )
                VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?)
                """,
                (
                    tenant_id,
                    worker_id,
                    status,
                    now_str,
                    now_str,
                    filepath,
                    camera_stream_id
                )
            )

            db_id = cur.lastrowid
            conn.commit()

            active_incidents[incident_key] = {
                "db_id": db_id,
                "tenant_id": tenant_id,
                "camera_stream_id": camera_stream_id,
                "start_epoch": current_time,
                "last_seen_epoch": current_time,
                "worker_id": worker_id
            }

            print(f"[OPEN] Incident {incident_key} started.")
            return db_id

        if is_compliant:
            keys_to_close = [
                key
                for key, incident in active_incidents.items()
                if incident["tenant_id"] == tenant_id
                and incident["camera_stream_id"] == camera_stream_id
                and incident["worker_id"] == worker_id
            ]

            for key in keys_to_close:
                close_incident(key)

        # REVIEW / UNKNOWN do not close an existing incident.
        return None

    finally:
        conn.close()


def close_incident(incident_key):
    """Close one active incident using its database ID."""

    incident = active_incidents.get(incident_key)

    if not incident:
        return

    db_id = incident["db_id"]
    tenant_id = incident["tenant_id"]

    last_seen = incident["last_seen_epoch"]

    duration = max(
        0,
        int(last_seen - incident["start_epoch"])
    )

    ended_at_str = datetime.fromtimestamp(
        last_seen
    ).strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db_connection()

    try:
        cur = conn.execute(
            """
            UPDATE continuous_incidents_v2
            SET
                ended_at = ?,
                last_seen_at = ?,
                duration_seconds = ?,
                incident_state = 'CLOSED'
            WHERE id = ?
              AND tenant_id = ?
              AND incident_state = 'OPEN'
            """,
            (
                ended_at_str,
                ended_at_str,
                duration,
                db_id,
                tenant_id
            )
        )

        conn.commit()

        if cur.rowcount > 0:
            print(
                f"[CLOSED] Incident {incident_key} "
                f"closed. Duration: {duration}s"
            )

        active_incidents.pop(incident_key, None)

    finally:
        conn.close()


def cleanup_ghosts(
    tenant_id=None,
    camera_stream_id=None
):
    """
    Close incidents that have not been detected within
    the configured grace period.
    """

    current_time = time.time()

    keys_to_close = []

    for incident_key, incident in list(active_incidents.items()):

        if tenant_id is not None:
            if incident["tenant_id"] != tenant_id:
                continue

        if camera_stream_id is not None:
            if incident["camera_stream_id"] != camera_stream_id:
                continue

        elapsed = (
            current_time - incident["last_seen_epoch"]
        )

        if elapsed > GRACE_PERIOD_SECONDS:
            keys_to_close.append(incident_key)

    for incident_key in keys_to_close:
        print(
            f"[GHOST] Incident {incident_key} "
            f"exceeded grace period. Closing."
        )
        close_incident(incident_key)

    """Requirement: Close the incident only when violation has remained undetected for configurable grace period."""
    current_time = time.time()
    for incident_key in list(active_incidents.keys()):
        if current_time - active_incidents[incident_key]["last_seen_epoch"] > GRACE_PERIOD_SECONDS:
            print(f"[GHOST] Incident {incident_key} exceeded grace period. Closing.")
            close_incident(incident_key)

def get_recent_logs(tenant_id: int, limit=20):
    """Returns recent incident logs for one tenant only."""
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(
            """
            SELECT *
            FROM continuous_incidents_v2
            WHERE tenant_id = ?
            ORDER BY started_at DESC
            LIMIT ?
            """,
            conn,
            params=(tenant_id, limit)
        )
        return df
    except Exception as e:
        print(f"[Database Error] get_recent_logs: {e}")
        return pd.DataFrame()
    finally:
        conn.close()


def get_incident_details(tenant_id: int, incident_id: int):
    """
    Retrieve one incident belonging to a specific tenant.
    Returns incident details as a dictionary, or None if not found.
    """
    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT
                id,
                tenant_id,
                worker_id,
                violation_type,
                started_at,
                last_seen_at,
                ended_at,
                duration_seconds,
                incident_state,
                screenshot_path,
                review_status,
                reviewer_notes,
                reviewed_at,
                reviewed_by
            FROM continuous_incidents_v2
            WHERE id = ?
              AND tenant_id = ?
            """,
            (incident_id, tenant_id)
        ).fetchone()

        if row is None:
            return None

        columns = [
            "id",
            "tenant_id",
            "worker_id",
            "violation_type",
            "started_at",
            "last_seen_at",
            "ended_at",
            "duration_seconds",
            "incident_state",
            "screenshot_path",
            "review_status",
            "reviewer_notes",
            "reviewed_at",
            "reviewed_by"
        ]

        return dict(zip(columns, row))

    finally:
        conn.close()

def log_static_incident(tenant_id, worker_id, status, frame_rgb):
    """One-shot incident log for a specific tenant."""
    os.makedirs(VIOLATIONS_DIR, exist_ok=True)
    now = datetime.now()
    filepath = os.path.join(
        VIOLATIONS_DIR,
        f"tenant_{tenant_id}_worker_{worker_id}_{now.strftime('%Y%m%d_%H%M%S_%f')}.jpg"
    )
    cv2.imwrite(
        filepath,
        cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
    )
    t = now.strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO continuous_incidents_v2 (
                tenant_id,
                worker_id,
                violation_type,
                started_at,
                last_seen_at,
                ended_at,
                duration_seconds,
                incident_state,
                screenshot_path,
                review_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (tenant_id, worker_id, status, t, t, t, 0, "CLOSED", filepath, "PENDING_REVIEW"),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()

def get_pending_reviews(tenant_id: int, limit=50):
    """Returns pending incidents for one tenant only."""
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(
            """
            SELECT *
            FROM continuous_incidents_v2
            WHERE tenant_id = ?
              AND review_status = 'PENDING_REVIEW'
            ORDER BY started_at DESC
            LIMIT ?
            """,
            conn,
            params=(tenant_id, limit)
        )
        return df.to_dict(orient="records")
    finally:
        conn.close()

def update_incident_review(
    tenant_id: int,
    incident_id: int,
    review_status: str,
    reviewer_notes: str = "",
    reviewed_by: int = None
):
    """Updates a tenant's incident review and records the reviewing user."""
    conn = get_db_connection()
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE continuous_incidents_v2
            SET
                review_status = ?,
                reviewer_notes = ?,
                reviewed_at = ?,
                reviewed_by = ?
            WHERE id = ?
              AND tenant_id = ?
            """,
            (
                review_status,
                reviewer_notes,
                now_str,
                reviewed_by,
                incident_id,
                tenant_id
            )
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ---------- Automation DB Helpers ----------

def get_active_tenant_ids():
    """Return IDs of all ACTIVE tenants."""
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT id FROM tenants WHERE status = 'ACTIVE' ORDER BY id"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def get_alert_settings(tenant_id: int) -> dict:
    """Return alert configuration for a tenant (with defaults if unconfigured)."""
    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT tenant_id, webhook_url, alert_email, cooldown_seconds, enabled, updated_at
            FROM tenant_alert_settings
            WHERE tenant_id = ?
            """,
            (tenant_id,),
        ).fetchone()
        if not row:
            return {
                "tenant_id": tenant_id,
                "webhook_url": "",
                "alert_email": "",
                "cooldown_seconds": 300,
                "enabled": True,
                "updated_at": None,
            }
        return {
            "tenant_id": row[0],
            "webhook_url": row[1] or "",
            "alert_email": row[2] or "",
            "cooldown_seconds": int(row[3]),
            "enabled": bool(row[4]),
            "updated_at": row[5],
        }
    finally:
        conn.close()


def upsert_alert_settings(
    tenant_id: int,
    webhook_url: str = "",
    alert_email: str = "",
    cooldown_seconds: int = 300,
    enabled: bool = True,
) -> dict:
    """Create or update alert settings for a tenant."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        conn.execute(
            """
            INSERT INTO tenant_alert_settings (
                tenant_id, webhook_url, alert_email, cooldown_seconds, enabled, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(tenant_id) DO UPDATE SET
                webhook_url = excluded.webhook_url,
                alert_email = excluded.alert_email,
                cooldown_seconds = excluded.cooldown_seconds,
                enabled = excluded.enabled,
                updated_at = excluded.updated_at
            """,
            (tenant_id, webhook_url.strip(), alert_email.strip(), int(cooldown_seconds), int(bool(enabled)), now_str),
        )
        conn.commit()
    finally:
        conn.close()
    return get_alert_settings(tenant_id)


def was_alert_recently_sent(
    tenant_id: int,
    worker_id: str,
    violation_type: str,
    cooldown_seconds: int,
) -> bool:
    """Check whether a SENT alert exists for the same tenant/worker/violation within cooldown."""
    if cooldown_seconds <= 0:
        return False
    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT created_at
            FROM alert_logs
            WHERE tenant_id = ?
              AND worker_id = ?
              AND violation_type = ?
              AND status = 'SENT'
            ORDER BY id DESC
            LIMIT 1
            """,
            (tenant_id, str(worker_id), violation_type),
        ).fetchone()
        if not row or not row[0]:
            return False
        last_dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
        return (datetime.now() - last_dt).total_seconds() < cooldown_seconds
    finally:
        conn.close()


def log_alert_event(
    tenant_id: int,
    incident_id,
    worker_id,
    violation_type: str,
    channel: str,
    destination: str,
    status: str,
    error_message: str = "",
) -> int:
    """Persist an alert dispatch record for audit and cooldown tracking."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO alert_logs (
                tenant_id, incident_id, worker_id, violation_type,
                channel, destination, status, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                incident_id,
                str(worker_id) if worker_id is not None else "",
                violation_type,
                channel,
                destination,
                status,
                error_message[:500],
                now_str,
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_recent_alert_logs(tenant_id: int, limit: int = 50) -> list:
    """Return recent alert delivery logs for one tenant."""
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(
            """
            SELECT id, tenant_id, incident_id, worker_id, violation_type,
                   channel, destination, status, error_message, created_at
            FROM alert_logs
            WHERE tenant_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(tenant_id, limit),
        )
        return df.to_dict(orient="records")
    finally:
        conn.close()


def get_incident_metrics(tenant_id: int, hours: int = 24) -> dict:
    """Aggregate incident metrics for a tenant over the lookback window."""
    conn = get_db_connection()
    try:
        cutoff = datetime.fromtimestamp(time.time() - hours * 3600).strftime("%Y-%m-%d %H:%M:%S")
        rows = conn.execute(
            """
            SELECT violation_type, review_status, COUNT(*), COALESCE(SUM(duration_seconds), 0)
            FROM continuous_incidents_v2
            WHERE tenant_id = ?
              AND started_at >= ?
            GROUP BY violation_type, review_status
            """,
            (tenant_id, cutoff),
        ).fetchall()

        total = 0
        confirmed = 0
        pending = 0
        dismissed = 0
        total_duration = 0
        by_type = {}
        for v_type, r_status, cnt, dur in rows:
            total += cnt
            total_duration += dur
            by_type[v_type] = by_type.get(v_type, 0) + cnt
            if r_status == "CONFIRMED_VIOLATION":
                confirmed += cnt
            elif r_status == "DISMISSED_FALSE_ALARM":
                dismissed += cnt
            else:
                pending += cnt

        return {
            "tenant_id": tenant_id,
            "period_hours": hours,
            "total_incidents": total,
            "confirmed_violations": confirmed,
            "pending_reviews": pending,
            "dismissed_alarms": dismissed,
            "total_duration_seconds": total_duration,
            "by_violation_type": by_type,
        }
    finally:
        conn.close()


def save_compliance_report(metrics: dict, summary_markdown: str) -> dict:
    """Persist a generated compliance report and return the stored record."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO compliance_reports (
                tenant_id, period_hours, total_incidents, confirmed_violations,
                pending_reviews, dismissed_alarms, summary_markdown, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                metrics["tenant_id"],
                metrics["period_hours"],
                metrics["total_incidents"],
                metrics["confirmed_violations"],
                metrics["pending_reviews"],
                metrics["dismissed_alarms"],
                summary_markdown,
                now_str,
            ),
        )
        conn.commit()
        report_id = cur.lastrowid
        return {
            "id": report_id,
            "tenant_id": metrics["tenant_id"],
            "period_hours": metrics["period_hours"],
            "total_incidents": metrics["total_incidents"],
            "confirmed_violations": metrics["confirmed_violations"],
            "pending_reviews": metrics["pending_reviews"],
            "dismissed_alarms": metrics["dismissed_alarms"],
            "summary_markdown": summary_markdown,
            "created_at": now_str,
        }
    finally:
        conn.close()


def get_recent_reports(tenant_id: int, limit: int = 20) -> list:
    """Return recent automated compliance reports for one tenant."""
    conn = get_db_connection()
    try:
        df = pd.read_sql_query(
            """
            SELECT id, tenant_id, period_hours, total_incidents, confirmed_violations,
                   pending_reviews, dismissed_alarms, summary_markdown, created_at
            FROM compliance_reports
            WHERE tenant_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(tenant_id, limit),
        )
        return df.to_dict(orient="records")
    finally:
        conn.close()


def create_camera_stream(
    tenant_id: int,
    name: str,
    source_url: str,
    conf_threshold: float = 0.4,
    frame_skip: int = 10,
    safe_zone_json: str = "",
    enabled: bool = True,
) -> dict:
    """Register a camera/RTSP/video stream for a tenant."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO camera_streams (
                tenant_id, name, source_url, conf_threshold, frame_skip,
                safe_zone_json, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                name.strip(),
                source_url.strip(),
                float(conf_threshold),
                int(frame_skip),
                safe_zone_json or "",
                int(bool(enabled)),
                now_str,
            ),
        )
        conn.commit()
        stream_id = cur.lastrowid
    finally:
        conn.close()
    return get_camera_stream(tenant_id, stream_id)


def get_camera_stream(tenant_id: int, stream_id: int):
    """Fetch a single camera stream owned by tenant_id."""
    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT id, tenant_id, name, source_url, conf_threshold, frame_skip,
                   safe_zone_json, enabled, last_run_at, last_error, created_at
            FROM camera_streams
            WHERE id = ? AND tenant_id = ?
            """,
            (stream_id, tenant_id),
        ).fetchone()
        if not row:
            return None
        return _stream_row_to_dict(row)
    finally:
        conn.close()


def list_camera_streams(tenant_id: int = None, enabled_only: bool = False) -> list:
    """List camera streams, optionally scoped to one tenant and/or enabled status."""
    conn = get_db_connection()
    try:
        clauses = []
        params = []
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if enabled_only:
            clauses.append("enabled = 1")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT id, tenant_id, name, source_url, conf_threshold, frame_skip,
                   safe_zone_json, enabled, last_run_at, last_error, created_at
            FROM camera_streams
            {where}
            ORDER BY id DESC
            """,
            params,
        ).fetchall()
        return [_stream_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def set_camera_stream_enabled(tenant_id: int, stream_id: int, enabled: bool) -> bool:
    """Enable or pause a tenant's camera stream."""
    conn = get_db_connection()
    try:
        cur = conn.execute(
            "UPDATE camera_streams SET enabled = ? WHERE id = ? AND tenant_id = ?",
            (int(bool(enabled)), stream_id, tenant_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def update_camera_stream_status(stream_id: int, last_error: str = "") -> None:
    """Record the latest execution timestamp and error message for a stream."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    try:
        conn.execute(
            "UPDATE camera_streams SET last_run_at = ?, last_error = ? WHERE id = ?",
            (now_str, (last_error or "")[:500], stream_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_camera_stream(tenant_id: int, stream_id: int) -> bool:
    """Delete a tenant's camera stream."""
    conn = get_db_connection()
    try:
        cur = conn.execute(
            "DELETE FROM camera_streams WHERE id = ? AND tenant_id = ?",
            (stream_id, tenant_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _stream_row_to_dict(row) -> dict:
    return {
        "id": row[0],
        "tenant_id": row[1],
        "name": row[2],
        "source_url": row[3],
        "conf_threshold": float(row[4]),
        "frame_skip": int(row[5]),
        "safe_zone_json": row[6] or "",
        "enabled": bool(row[7]),
        "last_run_at": row[8],
        "last_error": row[9] or "",
        "created_at": row[10],
    }

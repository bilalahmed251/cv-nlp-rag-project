"""Real-time violation alert dispatching (Webhook and SMTP email) with cooldown."""
import os
import smtplib
from email.message import EmailMessage
import requests
import database


def _send_webhook(webhook_url: str, payload: dict) -> tuple[bool, str]:
    """POST alert payload to a Slack/Discord/generic webhook URL."""
    try:
        resp = requests.post(webhook_url, json=payload, timeout=5)
        if 200 <= resp.status_code < 300:
            return True, ""
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return False, str(exc)


def _send_email(recipient: str, subject: str, body: str) -> tuple[bool, str]:
    """Send an alert email using SMTP environment settings."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    sender = os.getenv("SMTP_FROM", smtp_user or "alerts@safety-compliance.local")

    if not smtp_host:
        return False, "SMTP_HOST not configured"

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            if smtp_user and smtp_password:
                server.login(smtp_user, smtp_password)
            server.send_message(msg)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def dispatch_violation_alert(
    tenant_id: int,
    incident_id,
    worker_id,
    violation_type: str,
    source: str = "api",
) -> list[dict]:
    """Send configured alerts for one violation if enabled and outside cooldown."""
    settings = database.get_alert_settings(tenant_id)
    if not settings["enabled"]:
        return []

    if database.was_alert_recently_sent(
        tenant_id=tenant_id,
        worker_id=str(worker_id),
        violation_type=violation_type,
        cooldown_seconds=settings["cooldown_seconds"],
    ):
        log_id = database.log_alert_event(
            tenant_id=tenant_id,
            incident_id=incident_id,
            worker_id=worker_id,
            violation_type=violation_type,
            channel="cooldown",
            destination="suppressed",
            status="SKIPPED_COOLDOWN",
        )
        return [{"id": log_id, "channel": "cooldown", "status": "SKIPPED_COOLDOWN"}]

    results = []
    text_summary = (
        f"[Safety Alert] Tenant {tenant_id} | Incident #{incident_id} | "
        f"Worker {worker_id} | {violation_type} (source: {source})"
    )

    if settings["webhook_url"]:
        payload = {
            "text": text_summary,
            "tenant_id": tenant_id,
            "incident_id": incident_id,
            "worker_id": str(worker_id),
            "violation_type": violation_type,
            "source": source,
        }
        ok, err = _send_webhook(settings["webhook_url"], payload)
        status = "SENT" if ok else "FAILED"
        log_id = database.log_alert_event(
            tenant_id=tenant_id,
            incident_id=incident_id,
            worker_id=worker_id,
            violation_type=violation_type,
            channel="webhook",
            destination=settings["webhook_url"],
            status=status,
            error_message=err,
        )
        results.append({"id": log_id, "channel": "webhook", "status": status, "error": err})

    if settings["alert_email"]:
        ok, err = _send_email(
            recipient=settings["alert_email"],
            subject=f"Safety Violation Alert: {violation_type}",
            body=text_summary,
        )
        status = "SENT" if ok else "FAILED"
        log_id = database.log_alert_event(
            tenant_id=tenant_id,
            incident_id=incident_id,
            worker_id=worker_id,
            violation_type=violation_type,
            channel="email",
            destination=settings["alert_email"],
            status=status,
            error_message=err,
        )
        results.append({"id": log_id, "channel": "email", "status": status, "error": err})

    return results


def dispatch_batch_alerts(
    tenant_id: int,
    violations: list[dict],
    source: str = "api",
) -> list[dict]:
    """Dispatch alerts for a list of logged violations ({incident_id, worker_id, status})."""
    all_results = []
    for item in violations:
        all_results.extend(
            dispatch_violation_alert(
                tenant_id=tenant_id,
                incident_id=item.get("incident_id"),
                worker_id=item.get("worker_id"),
                violation_type=item.get("status", "VIOLATION"),
                source=source,
            )
        )
    return all_results

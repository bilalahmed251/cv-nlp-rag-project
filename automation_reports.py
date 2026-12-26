"""Automated periodic safety compliance reporting and background scheduler."""
import os
import threading
import database
import automation_alerts


def _build_fallback_summary(metrics: dict) -> str:
    """Create a deterministic markdown summary when LLM generation is unavailable."""
    breakdown_lines = [
        f"- {k}: {v}" for k, v in sorted(metrics["by_violation_type"].items())
    ] or ["- No violations recorded in this window."]
    breakdown = "\n".join(breakdown_lines)
    return (
        f"## Automated Safety Compliance Summary (Last {metrics['period_hours']}h)\n\n"
        f"- **Total Incidents:** {metrics['total_incidents']}\n"
        f"- **Confirmed Violations:** {metrics['confirmed_violations']}\n"
        f"- **Pending Review:** {metrics['pending_reviews']}\n"
        f"- **Dismissed False Alarms:** {metrics['dismissed_alarms']}\n"
        f"- **Total Violation Duration (s):** {metrics['total_duration_seconds']}\n\n"
        f"### Breakdown by Type\n{breakdown}\n"
    )


def generate_tenant_report(
    tenant_id: int,
    hours: int = 24,
    nlp_engine=None,
    notify: bool = False,
) -> dict:
    """Aggregate tenant metrics, generate an AI/fallback summary, and store it."""
    metrics = database.get_incident_metrics(tenant_id=tenant_id, hours=hours)
    summary = _build_fallback_summary(metrics)

    if nlp_engine is not None and getattr(nlp_engine, "client", None) is not None:
        prompt = (
            "You are an AI Construction Safety Officer. Summarize the following "
            f"last {hours}-hour compliance metrics into a concise executive report "
            "with key risks and next actions:\n\n"
            f"{summary}"
        )
        try:
            ai_text = nlp_engine._generate(prompt)
            if ai_text and ai_text.strip():
                summary = ai_text.strip()
        except Exception as exc:
            print(f"[Report Scheduler] AI summary fallback for tenant {tenant_id}: {exc}")

    saved = database.save_compliance_report(metrics, summary)

    if notify and metrics["total_incidents"] > 0:
        automation_alerts.dispatch_violation_alert(
            tenant_id=tenant_id,
            incident_id=saved["id"],
            worker_id="REPORT",
            violation_type=(
                f"DAILY_SUMMARY ({metrics['total_incidents']} incidents, "
                f"{metrics['pending_reviews']} pending)"
            ),
            source="scheduled_report",
        )

    return saved


def run_scheduled_cycle(nlp_engine=None, hours: int = 24) -> int:
    """Close stale ghost incidents and generate reports for all active tenants."""
    database.cleanup_ghosts()
    tenant_ids = database.get_active_tenant_ids()
    generated = 0
    for tid in tenant_ids:
        generate_tenant_report(tenant_id=tid, hours=hours, nlp_engine=nlp_engine, notify=True)
        generated += 1
    return generated


class ReportScheduler:
    """Lightweight daemon scheduler for periodic compliance reports and cleanup."""

    def __init__(self, nlp_engine=None):
        self._nlp_engine = nlp_engine
        self._stop_event = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        interval_hours = float(os.getenv("REPORT_INTERVAL_HOURS", "24"))
        interval_seconds = max(60.0, interval_hours * 3600.0)
        self._stop_event.clear()

        def _loop():
            while not self._stop_event.wait(interval_seconds):
                try:
                    run_scheduled_cycle(nlp_engine=self._nlp_engine, hours=int(interval_hours))
                except Exception as exc:
                    print(f"[ReportScheduler Error] {exc}")

        self._thread = threading.Thread(target=_loop, daemon=True, name="report-scheduler")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

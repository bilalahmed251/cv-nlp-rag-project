"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import MarkdownReport from "@/components/MarkdownReport";
import {
  AlertLogItem,
  CameraStream,
  ComplianceReport,
  createCameraStream,
  deleteCameraStream,
  generateReport,
  getAlertLogs,
  getAlertSettings,
  getCameraStreams,
  getReports,
  toggleCameraStream,
  updateAlertSettings,
} from "@/lib/api";

interface AutomationPanelProps {
  onUnauthorized: () => void;
}

export default function AutomationPanel({
  onUnauthorized,
}: AutomationPanelProps) {
  const [webhookUrl, setWebhookUrl] = useState("");
  const [alertEmail, setAlertEmail] = useState("");
  const [cooldownSeconds, setCooldownSeconds] = useState(300);
  const [alertsEnabled, setAlertsEnabled] = useState(true);
  const [alertLogs, setAlertLogs] = useState<AlertLogItem[]>([]);
  const [alertStatusMsg, setAlertStatusMsg] = useState<string | null>(null);

  const [reports, setReports] = useState<ComplianceReport[]>([]);
  const [reportHours, setReportHours] = useState(24);
  const [reportNotify, setReportNotify] = useState(false);
  const [reportLoading, setReportLoading] = useState(false);

  const [streams, setStreams] = useState<CameraStream[]>([]);
  const [streamName, setStreamName] = useState("");
  const [streamUrl, setStreamUrl] = useState("");
  const [streamConf, setStreamConf] = useState(0.4);
  const [streamSkip, setStreamSkip] = useState(10);
  const [streamSafeZone, setStreamSafeZone] = useState("");

  const [error, setError] = useState<string | null>(null);

  const handleApiError = useCallback(
    (err: unknown) => {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Automation request failed.");
    },
    [onUnauthorized]
  );

  const applyLoadedData = useCallback(
    (
      settings: Awaited<ReturnType<typeof getAlertSettings>>,
      logs: AlertLogItem[],
      reps: ComplianceReport[],
      strms: CameraStream[]
    ) => {
      setWebhookUrl(settings.webhook_url);
      setAlertEmail(settings.alert_email);
      setCooldownSeconds(settings.cooldown_seconds);
      setAlertsEnabled(settings.enabled);
      setAlertLogs(logs);
      setReports(reps);
      setStreams(strms);
    },
    []
  );

  const loadAll = useCallback(async () => {
    try {
      const [settings, logs, reps, strms] = await Promise.all([
        getAlertSettings(),
        getAlertLogs(),
        getReports(),
        getCameraStreams(),
      ]);
      applyLoadedData(settings, logs, reps, strms);
    } catch (err) {
      handleApiError(err);
    }
  }, [applyLoadedData, handleApiError]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      getAlertSettings(),
      getAlertLogs(),
      getReports(),
      getCameraStreams(),
    ])
      .then(([settings, logs, reps, strms]) => {
        if (!cancelled) {
          applyLoadedData(settings, logs, reps, strms);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          handleApiError(err);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [applyLoadedData, handleApiError]);

  async function handleSaveAlerts(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setAlertStatusMsg(null);
    try {
      await updateAlertSettings({
        webhook_url: webhookUrl,
        alert_email: alertEmail,
        cooldown_seconds: cooldownSeconds,
        enabled: alertsEnabled,
      });
      setAlertStatusMsg("Alert settings saved.");
      await loadAll();
    } catch (err) {
      handleApiError(err);
    }
  }

  async function handleGenerateReport() {
    setError(null);
    setReportLoading(true);
    try {
      await generateReport(reportHours, reportNotify);
      await loadAll();
    } catch (err) {
      handleApiError(err);
    } finally {
      setReportLoading(false);
    }
  }

  async function handleAddStream(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await createCameraStream({
        name: streamName,
        source_url: streamUrl,
        conf_threshold: streamConf,
        frame_skip: streamSkip,
        safe_zone_json: streamSafeZone,
        enabled: true,
      });
      setStreamName("");
      setStreamUrl("");
      setStreamSafeZone("");
      await loadAll();
    } catch (err) {
      handleApiError(err);
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* 1. Real-time Alerts */}
      <div className="grid gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSaveAlerts}
          className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-5"
        >
          <div>
            <h2 className="text-lg font-semibold text-white">
              Real-Time Alert Channels
            </h2>
            <p className="text-xs text-slate-400">
              Automatically dispatches Slack/Discord webhooks or SMTP emails
              when violations occur.
            </p>
          </div>

          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Webhook URL (Slack / Discord / Custom)
            </label>
            <input
              type="url"
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder="https://hooks.slack.com/services/..."
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-600 focus:border-amber-400 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Supervisor Email
            </label>
            <input
              type="email"
              value={alertEmail}
              onChange={(e) => setAlertEmail(e.target.value)}
              placeholder="safety-lead@company.com"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-600 focus:border-amber-400 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Cooldown (seconds)
            </label>
            <input
              type="number"
              min={0}
              value={cooldownSeconds}
              onChange={(e) => setCooldownSeconds(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-amber-400 focus:outline-none"
            />
          </div>

          <label className="flex items-center gap-2 text-sm text-slate-300">
            <input
              type="checkbox"
              checked={alertsEnabled}
              onChange={(e) => setAlertsEnabled(e.target.checked)}
              className="h-4 w-4 accent-amber-500"
            />
            Alerts Enabled
          </label>

          {alertStatusMsg && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
              {alertStatusMsg}
            </div>
          )}

          <button
            type="submit"
            className="w-full rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-amber-400"
          >
            Save Alert Settings
          </button>
        </form>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-7">
          <h3 className="mb-3 text-base font-semibold text-white">
            Alert Dispatch History ({alertLogs.length})
          </h3>
          {alertLogs.length === 0 ? (
            <p className="text-xs text-slate-500">
              No alert dispatches recorded yet.
            </p>
          ) : (
            <div className="max-h-64 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-2">Time</th>
                    <th className="py-2 pr-2">Channel</th>
                    <th className="py-2 pr-2">Violation</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 text-slate-300">
                  {alertLogs.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2 pr-2">{a.created_at}</td>
                      <td className="py-2 pr-2 uppercase">{a.channel}</td>
                      <td className="py-2 pr-2">{a.violation_type}</td>
                      <td className="py-2 font-mono">{a.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* 2. Automated Compliance Reports */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-white">
              Automated Daily Compliance Reports ({reports.length})
            </h2>
            <p className="text-xs text-slate-400">
              Scheduled job summarizes incidents every 24h; trigger manually
              here anytime.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="number"
              min={1}
              max={720}
              value={reportHours}
              onChange={(e) => setReportHours(Number(e.target.value))}
              className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
              title="Lookback hours"
            />
            <span className="text-xs text-slate-400">hrs</span>
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={reportNotify}
                onChange={(e) => setReportNotify(e.target.checked)}
                className="accent-amber-500"
              />
              Notify
            </label>
            <button
              type="button"
              disabled={reportLoading}
              onClick={handleGenerateReport}
              className="rounded-lg bg-amber-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
            >
              {reportLoading ? "Generating..." : "Generate Report Now"}
            </button>
          </div>
        </div>

        {reports.length === 0 ? (
          <p className="text-xs text-slate-500">
            No generated reports yet. Click Generate Report Now to create one.
          </p>
        ) : (
          <div className="space-y-3">
            {reports.slice(0, 3).map((r) => (
              <div
                key={r.id}
                className="rounded-xl border border-slate-800 bg-slate-950 p-4"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                  <span className="font-semibold text-slate-200">
                    Report #{r.id} • Last {r.period_hours}h
                  </span>
                  <span>
                    Total: {r.total_incidents} | Confirmed:{" "}
                    {r.confirmed_violations} | Pending: {r.pending_reviews} |{" "}
                    {r.created_at}
                  </span>
                </div>
                <MarkdownReport content={r.summary_markdown} />
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 3. Live Camera / RTSP Stream Worker */}
      <div className="grid gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleAddStream}
          className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-5"
        >
          <div>
            <h2 className="text-lg font-semibold text-white">
              Register RTSP / Video Stream
            </h2>
            <p className="text-xs text-slate-400">
              Background worker tracks workers with ByteTrack and auto-logs
              violations.
            </p>
          </div>

          <input
            type="text"
            required
            value={streamName}
            onChange={(e) => setStreamName(e.target.value)}
            placeholder="Camera Name (e.g., North Gate Cam)"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500"
          />
          <input
            type="text"
            required
            value={streamUrl}
            onChange={(e) => setStreamUrl(e.target.value)}
            placeholder="rtsp://... or local video path"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500"
          />
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400">
                Confidence
              </label>
              <input
                type="number"
                step="0.05"
                min="0.1"
                max="0.95"
                value={streamConf}
                onChange={(e) => setStreamConf(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400">
                Frame Skip
              </label>
              <input
                type="number"
                min={1}
                value={streamSkip}
                onChange={(e) => setStreamSkip(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
              />
            </div>
          </div>
          <input
            type="text"
            value={streamSafeZone}
            onChange={(e) => setStreamSafeZone(e.target.value)}
            placeholder="Optional Safe Zone JSON"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500"
          />
          <button
            type="submit"
            className="w-full rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-amber-400"
          >
            Add Camera Stream
          </button>
        </form>

        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-7">
          <h3 className="mb-3 text-base font-semibold text-white">
            Monitored Streams ({streams.length})
          </h3>
          {streams.length === 0 ? (
            <p className="text-xs text-slate-500">
              No camera streams registered yet.
            </p>
          ) : (
            <div className="space-y-3">
              {streams.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-col gap-2 rounded-xl border border-slate-800 bg-slate-950 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-100">
                        {s.name}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          s.enabled
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {s.enabled ? "ACTIVE" : "PAUSED"}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-slate-400">
                      {s.source_url}
                    </p>
                    {s.last_error && (
                      <p className="mt-1 text-[11px] text-rose-400">
                        Last error: {s.last_error}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        await toggleCameraStream(s.id, !s.enabled);
                        await loadAll();
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-amber-500/40"
                    >
                      {s.enabled ? "Pause" : "Resume"}
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await deleteCameraStream(s.id);
                        await loadAll();
                      }}
                      className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}


"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import MarkdownReport from "@/components/MarkdownReport";
import {
  AlertLogItem,
  CameraStream,
  ComplianceReport,
  createCameraStream,
  deleteCameraStream,
  generateReport,
  getReports,
  getAlertLogs,
  getAlertSettings,
  getCameraStreams,
  getCameraStreamFrame,
  toggleCameraStream,
  updateAlertSettings,
} from "@/lib/api";

interface AutomationPanelProps {
  onUnauthorized: () => void;
}

interface FramePreview {
  url: string | null;
  status: "loading" | "waiting" | "available" | "error" | "paused";
  error?: string;
  updatedAt?: string;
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

  const [framePreviews, setFramePreviews] = useState<
    Record<number, FramePreview>
  >({});

  const [error, setError] = useState<string | null>(null);
  const [streamActionLoading, setStreamActionLoading] = useState<number | null>(
    null
  );

  // Keep track of object URLs so they can be revoked and memory is not leaked.
  const frameUrlsRef = useRef<Record<number, string>>({});

  const handleApiError = useCallback(
    (err: unknown) => {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }

      setError(
        err instanceof Error ? err.message : "Automation request failed."
      );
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

  // Automatically fetch the latest processed frame for each active stream.
  useEffect(() => {
    let cancelled = false;
    let polling = false;

    const activeStreams = streams.filter((stream) => stream.enabled);

    // Mark paused streams and remove their old previews.
    streams
      .filter((stream) => !stream.enabled)
      .forEach((stream) => {
        const oldUrl = frameUrlsRef.current[stream.id];

        if (oldUrl) {
          URL.revokeObjectURL(oldUrl);
          delete frameUrlsRef.current[stream.id];
        }

        setFramePreviews((previous) => ({
          ...previous,
          [stream.id]: {
            url: null,
            status: "paused",
          },
        }));
      });

    async function refreshFrames() {
      if (polling || cancelled) return;
      polling = true;

      try {
        await Promise.all(
          activeStreams.map(async (stream) => {
            try {
              const blob = await getCameraStreamFrame(stream.id);

              if (cancelled) return;

              if (!blob) {
                const oldUrl = frameUrlsRef.current[stream.id];

                if (oldUrl) {
                  URL.revokeObjectURL(oldUrl);
                  delete frameUrlsRef.current[stream.id];
                }

                setFramePreviews((previous) => ({
                  ...previous,
                  [stream.id]: {
                    url: null,
                    status: "waiting",
                  },
                }));

                return;
              }

              const newUrl = URL.createObjectURL(blob);
              const oldUrl = frameUrlsRef.current[stream.id];

              if (oldUrl) {
                URL.revokeObjectURL(oldUrl);
              }

              frameUrlsRef.current[stream.id] = newUrl;

              setFramePreviews((previous) => ({
                ...previous,
                [stream.id]: {
                  url: newUrl,
                  status: "available",
                  updatedAt: new Date().toLocaleTimeString(),
                },
              }));
            } catch (err) {
              if (cancelled) return;

              if (
                err instanceof Error &&
                err.name === "UnauthorizedError"
              ) {
                handleApiError(err);
                return;
              }

              setFramePreviews((previous) => ({
                ...previous,
                [stream.id]: {
                  url: previous[stream.id]?.url || null,
                  status: "error",
                  error:
                    err instanceof Error
                      ? err.message
                      : "Could not load camera frame.",
                },
              }));
            }
          })
        );
      } finally {
        polling = false;
      }
    }

    if (activeStreams.length > 0) {
      // Fetch immediately, then refresh every 5 seconds.
      refreshFrames();
      const interval = window.setInterval(refreshFrames, 5000);

      return () => {
        cancelled = true;
        window.clearInterval(interval);

        Object.values(frameUrlsRef.current).forEach((url) => {
          URL.revokeObjectURL(url);
        });

        frameUrlsRef.current = {};
      };
    }

    return () => {
      cancelled = true;

      Object.values(frameUrlsRef.current).forEach((url) => {
        URL.revokeObjectURL(url);
      });

      frameUrlsRef.current = {};
    };
  }, [streams, handleApiError]);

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

  async function handleToggleStream(stream: CameraStream) {
    setError(null);
    setStreamActionLoading(stream.id);

    try {
      await toggleCameraStream(stream.id, !stream.enabled);
      await loadAll();
    } catch (err) {
      handleApiError(err);
    } finally {
      setStreamActionLoading(null);
    }
  }

  async function handleDeleteStream(streamId: number) {
    const confirmed = window.confirm(
      "Are you sure you want to delete this camera stream?"
    );

    if (!confirmed) return;

    setError(null);
    setStreamActionLoading(streamId);

    try {
      await deleteCameraStream(streamId);

      const oldUrl = frameUrlsRef.current[streamId];

      if (oldUrl) {
        URL.revokeObjectURL(oldUrl);
        delete frameUrlsRef.current[streamId];
      }

      setFramePreviews((previous) => {
        const updated = { ...previous };
        delete updated[streamId];
        return updated;
      });

      await loadAll();
    } catch (err) {
      handleApiError(err);
    } finally {
      setStreamActionLoading(null);
    }
  }

  function getFrameStatus(stream: CameraStream): FramePreview {
    return (
      framePreviews[stream.id] || {
        url: null,
        status: stream.enabled ? "loading" : "paused",
      }
    );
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

      {/* 3. Camera Stream Registration and Preview */}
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
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-white">
                Monitored Streams ({streams.length})
              </h3>

              <p className="mt-1 text-xs text-slate-400">
                Latest processed camera frames. Preview refreshes every 5
                seconds.
              </p>
            </div>

            <button
              type="button"
              onClick={loadAll}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:border-amber-500/50"
            >
              Refresh Streams
            </button>
          </div>

          {streams.length === 0 ? (
            <p className="text-xs text-slate-500">
              No camera streams registered yet.
            </p>
          ) : (
            <div className="space-y-5">
              {streams.map((stream) => {
                const preview = getFrameStatus(stream);

                return (
                  <div
                    key={stream.id}
                    className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950"
                  >
                    <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-slate-100">
                            {stream.name}
                          </span>

                          <span
                            className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                              stream.enabled
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-slate-800 text-slate-400"
                            }`}
                          >
                            {stream.enabled ? "ACTIVE" : "PAUSED"}
                          </span>
                        </div>

                        <p className="mt-1 break-all font-mono text-[11px] text-slate-400">
                          {stream.source_url}
                        </p>

                        {stream.last_run_at && (
                          <p className="mt-1 text-[11px] text-slate-500">
                            Last worker run: {stream.last_run_at}
                          </p>
                        )}

                        {stream.last_error && (
                          <p className="mt-1 text-[11px] text-rose-400">
                            Worker error: {stream.last_error}
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-2">
                        <button
                          type="button"
                          disabled={streamActionLoading === stream.id}
                          onClick={() => handleToggleStream(stream)}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-amber-500/40 disabled:opacity-50"
                        >
                          {streamActionLoading === stream.id
                            ? "Please wait..."
                            : stream.enabled
                              ? "Pause"
                              : "Resume"}
                        </button>

                        <button
                          type="button"
                          disabled={streamActionLoading === stream.id}
                          onClick={() => handleDeleteStream(stream.id)}
                          className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
                        >
                          Delete
                        </button>
                      </div>
                    </div>

                    {/* Camera Frame Preview */}
                    <div className="border-t border-slate-800 bg-black">
                      <div className="flex items-center justify-between px-4 py-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Camera Preview
                        </span>

                        <span
                          className={`text-[11px] font-medium ${
                            preview.status === "available"
                              ? "text-emerald-400"
                              : preview.status === "error"
                                ? "text-rose-400"
                                : preview.status === "paused"
                                  ? "text-slate-500"
                                  : "text-amber-400"
                          }`}
                        >
                          {preview.status === "available"
                            ? "FRAME AVAILABLE"
                            : preview.status === "waiting"
                              ? "WAITING FOR FRAME"
                              : preview.status === "error"
                                ? "FRAME ERROR"
                                : preview.status === "paused"
                                  ? "STREAM PAUSED"
                                  : "CONNECTING..."}
                        </span>
                      </div>

                      <div className="flex min-h-48 items-center justify-center bg-black">
                        {preview.url && stream.enabled ? (
                          <img
                            src={preview.url}
                            alt={`Latest processed frame from ${stream.name}`}
                            className="max-h-[420px] w-full object-contain"
                          />
                        ) : (
                          <div className="px-4 py-12 text-center">
                            {preview.status === "error" ? (
                              <>
                                <p className="text-sm font-medium text-rose-400">
                                  Could not load camera frame
                                </p>

                                <p className="mt-1 text-xs text-slate-500">
                                  {preview.error}
                                </p>
                              </>
                            ) : preview.status === "paused" ||
                              !stream.enabled ? (
                              <p className="text-sm text-slate-500">
                                This camera stream is paused.
                              </p>
                            ) : (
                              <>
                                <div className="mx-auto mb-3 h-7 w-7 animate-spin rounded-full border-2 border-slate-700 border-t-amber-400" />

                                <p className="text-sm text-slate-400">
                                  Waiting for the camera worker...
                                </p>

                                <p className="mt-1 text-xs text-slate-600">
                                  A preview will appear when the first frame is
                                  processed.
                                </p>
                              </>
                            )}
                          </div>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 px-4 py-2">
                        <span className="text-[10px] text-slate-500">
                          {preview.updatedAt
                            ? `Last preview update: ${preview.updatedAt}`
                            : "No processed frame received yet"}
                        </span>

                        <span className="text-[10px] text-slate-500">
                          Auto-refresh: 5 seconds
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

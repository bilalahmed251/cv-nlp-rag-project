"use client";

import { useState } from "react";
import { IncidentRecord, submitReview } from "@/lib/api";

interface ReviewQueuePanelProps {
  pendingReviews: IncidentRecord[];
  recentLogs: IncidentRecord[];
  onRefresh: () => void;
  onUnauthorized: () => void;
}

export default function ReviewQueuePanel({
  pendingReviews,
  recentLogs,
  onRefresh,
  onUnauthorized,
}: ReviewQueuePanelProps) {
  const [notesById, setNotesById] = useState<Record<number, string>>({});
  const [submittingId, setSubmittingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleReview(
    incidentId: number,
    status: "CONFIRMED_VIOLATION" | "DISMISSED_FALSE_ALARM"
  ) {
    setError(null);
    setSubmittingId(incidentId);
    try {
      await submitReview(incidentId, status, notesById[incidentId] || "");
      onRefresh();
    } catch (err) {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to submit review.");
    } finally {
      setSubmittingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-white">
              Pending Supervisor Reviews ({pendingReviews.length})
            </h2>
            <p className="text-xs text-slate-400">
              Human-in-the-loop queue scoped strictly to your tenant. Every
              decision logs reviewer ID and timestamp.
            </p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-amber-500/50"
          >
            Refresh
          </button>
        </div>

        {error && (
          <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        {pendingReviews.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-500">
            No pending incidents awaiting review.
          </div>
        ) : (
          <div className="space-y-3">
            {pendingReviews.map((inc) => (
              <div
                key={inc.id}
                className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-950/80 p-4 md:flex-row md:items-center md:justify-between"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                      #{inc.id}
                    </span>
                    <span className="text-sm font-semibold text-rose-300">
                      {inc.violation_type}
                    </span>
                    <span className="text-xs text-slate-400">
                      Worker {inc.worker_id} • {inc.started_at}
                    </span>
                  </div>
                  <p className="font-mono text-[11px] text-slate-500">
                    {inc.screenshot_path}
                  </p>
                </div>

                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <input
                    type="text"
                    value={notesById[inc.id] || ""}
                    onChange={(e) =>
                      setNotesById((prev) => ({
                        ...prev,
                        [inc.id]: e.target.value,
                      }))
                    }
                    placeholder="Reviewer notes..."
                    className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-amber-400 focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={submittingId === inc.id}
                    onClick={() => handleReview(inc.id, "CONFIRMED_VIOLATION")}
                    className="rounded-lg bg-rose-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-400 disabled:opacity-60"
                  >
                    Confirm
                  </button>
                  <button
                    type="button"
                    disabled={submittingId === inc.id}
                    onClick={() => handleReview(inc.id, "DISMISSED_FALSE_ALARM")}
                    className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-60"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6">
        <h2 className="mb-4 text-lg font-semibold text-white">
          Recent Incident Audit Log ({recentLogs.length})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-3">ID</th>
                <th className="py-2 pr-3">Worker</th>
                <th className="py-2 pr-3">Violation</th>
                <th className="py-2 pr-3">Started</th>
                <th className="py-2 pr-3">Review Status</th>
                <th className="py-2 pr-3">Reviewed By</th>
                <th className="py-2">Reviewed At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-slate-300">
              {recentLogs.map((log) => (
                <tr key={log.id}>
                  <td className="py-2.5 pr-3 font-mono">#{log.id}</td>
                  <td className="py-2.5 pr-3">{log.worker_id}</td>
                  <td className="py-2.5 pr-3">{log.violation_type}</td>
                  <td className="py-2.5 pr-3">{log.started_at}</td>
                  <td className="py-2.5 pr-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        log.review_status === "CONFIRMED_VIOLATION"
                          ? "bg-rose-500/15 text-rose-300"
                          : log.review_status === "DISMISSED_FALSE_ALARM"
                            ? "bg-slate-800 text-slate-300"
                            : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {log.review_status}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 font-mono">
                    {log.reviewed_by ?? "-"}
                  </td>
                  <td className="py-2.5">{log.reviewed_at || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

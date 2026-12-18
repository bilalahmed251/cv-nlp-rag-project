
"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

import AnalyzePanel from "@/components/AnalyzePanel";
import AssistantPanel from "@/components/AssistantPanel";
import AutomationPanel from "@/components/AutomationPanel";
import LoginView from "@/components/LoginView";
import RagPolicyPanel from "@/components/RagPolicyPanel";
import ReviewQueuePanel from "@/components/ReviewQueuePanel";

import type { TabId } from "@/components/dashboard/Sidebar";
import Sidebar from "@/components/dashboard/Sidebar";

import {
  clearStoredToken,
  getPendingReviews,
  getRecentLogs,
  getStoredToken,
} from "@/lib/api";

import type { IncidentRecord } from "@/lib/api";

const AUTH_EVENT = "cv-rag-auth-change";

function subscribeAuth(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(AUTH_EVENT, callback);

  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(AUTH_EVENT, callback);
  };
}

function notifyAuthChange() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(AUTH_EVENT));
  }
}

function formatDate(value: string) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Invalid date";

  return date.toLocaleString();
}

export default function Home() {
  const token = useSyncExternalStore(
    subscribeAuth,
    () => getStoredToken(),
    () => null
  );

  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [recentLogs, setRecentLogs] = useState<IncidentRecord[]>([]);
  const [pendingReviews, setPendingReviews] = useState<IncidentRecord[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [apiStatus, setApiStatus] = useState<
    "checking" | "connected" | "disconnected"
  >("checking");
  const [apiError, setApiError] = useState<string | null>(null);

  const handleLogout = useCallback(() => {
    clearStoredToken();
    setRecentLogs([]);
    setPendingReviews([]);
    setApiStatus("disconnected");
    setApiError(null);
    notifyAuthChange();
  }, []);

  const refreshOperationalData = useCallback(async () => {
    if (!getStoredToken()) return;

    setIsLoading(true);
    setApiError(null);
    setApiStatus("checking");

    try {
      const [logs, pending] = await Promise.all([
        getRecentLogs(),
        getPendingReviews(),
      ]);

      setRecentLogs(logs);
      setPendingReviews(pending);
      setApiStatus("connected");
    } catch (err) {
      setApiStatus("disconnected");

      if (err instanceof Error && err.name === "UnauthorizedError") {
        handleLogout();
      } else {
        setApiError(
          err instanceof Error ? err.message : "Unable to load dashboard data."
        );
      }
    } finally {
      setIsLoading(false);
    }
  }, [handleLogout]);

  useEffect(() => {
    if (!token) return;

    let cancelled = false;

    async function loadDashboard() {
      try {
        const [logs, pending] = await Promise.all([
          getRecentLogs(),
          getPendingReviews(),
        ]);

        if (cancelled) return;

        setRecentLogs(logs);
        setPendingReviews(pending);
        setApiStatus("connected");
        setApiError(null);
      } catch (err) {
        if (cancelled) return;

        setApiStatus("disconnected");

        if (err instanceof Error && err.name === "UnauthorizedError") {
          handleLogout();
        } else {
          setApiError(
            err instanceof Error ? err.message : "Unable to load dashboard data."
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    loadDashboard();

    return () => {
      cancelled = true;
    };
  }, [token, handleLogout]);

  if (!token) {
    return <LoginView onLoginSuccess={notifyAuthChange} />;
  }

  const confirmedCount = recentLogs.filter(
    (log) => log.review_status === "CONFIRMED_VIOLATION"
  ).length;

  return (
    <div className="flex min-h-screen bg-[#080f1d] text-slate-100">
      <Sidebar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        onLogout={handleLogout}
      />

      <div className="min-w-0 flex-1">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 bg-[#0b1220] px-8 py-5">
          <div>
            <h1 className="text-xl font-semibold text-white">
              {activeTab === "overview" && "Dashboard Overview"}
              {activeTab === "monitoring" && "Live Monitoring"}
              {activeTab === "analyze" && "AI Analysis"}
              {activeTab === "reviews" && "Review Queue"}
              {activeTab === "rag" && "Safety Policies"}
              {activeTab === "assistant" && "AI Safety Assistant"}
              {activeTab === "automations" && "Automations"}
              {activeTab === "settings" && "Settings"}
            </h1>

            <p className="mt-1 text-sm text-slate-400">
              AI-powered workplace safety and compliance platform
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <span
                className={`h-2 w-2 rounded-full ${
                  apiStatus === "connected"
                    ? "bg-emerald-400"
                    : apiStatus === "checking"
                      ? "bg-amber-400"
                      : "bg-rose-400"
                }`}
              />

              <span className="text-xs text-slate-300">
                {apiStatus === "connected" && "Backend Connected"}
                {apiStatus === "checking" && "Checking Backend..."}
                {apiStatus === "disconnected" && "Backend Disconnected"}
              </span>
            </div>

            <button
              onClick={refreshOperationalData}
              disabled={isLoading}
              className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-50"
            >
              {isLoading ? "Refreshing..." : "Refresh Data"}
            </button>
          </div>
        </header>

        <main className="p-6 md:p-8">
          {activeTab === "overview" && (
            <div className="space-y-7">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  Safety Operations
                </h2>
                <p className="mt-1 text-sm text-slate-400">
                  Current incident and compliance overview.
                </p>
              </div>

              {apiError && (
                <div className="rounded-lg border border-rose-800 bg-rose-950/30 p-4 text-sm text-rose-300">
                  Failed to load dashboard data: {apiError}
                </div>
              )}

              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                <StatCard
                  title="Recent Incidents"
                  value={isLoading ? "..." : recentLogs.length}
                  description="Records returned by the API"
                  color="text-white"
                />

                <StatCard
                  title="Pending Reviews"
                  value={isLoading ? "..." : pendingReviews.length}
                  description="Awaiting human verification"
                  color="text-amber-400"
                />

                <StatCard
                  title="Confirmed Violations"
                  value={isLoading ? "..." : confirmedCount}
                  description="Confirmed in recent records"
                  color="text-rose-400"
                />
              </div>

              <div className="rounded-xl border border-slate-800 bg-[#111c2e] p-6">
                <h3 className="font-semibold text-white">Quick Actions</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Access your existing safety operations.
                </p>

                <div className="mt-5 flex flex-wrap gap-3">
                  <button
                    onClick={() => setActiveTab("analyze")}
                    className="rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-medium text-slate-950 hover:bg-cyan-400"
                  >
                    Start AI Analysis
                  </button>

                  <button
                    onClick={() => setActiveTab("reviews")}
                    className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm text-slate-200 hover:bg-slate-800"
                  >
                    Open Review Queue
                  </button>

                  <button
                    onClick={() => setActiveTab("rag")}
                    className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm text-slate-200 hover:bg-slate-800"
                  >
                    Open Safety Policies
                  </button>
                </div>
              </div>

              <div className="overflow-hidden rounded-xl border border-slate-800 bg-[#111c2e]">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 p-6">
                  <div>
                    <h3 className="font-semibold text-white">
                      Recent Incidents
                    </h3>
                    <p className="mt-1 text-sm text-slate-400">
                      Latest incident records from your workspace.
                    </p>
                  </div>

                  <button
                    onClick={() => setActiveTab("reviews")}
                    className="text-sm text-cyan-400 hover:text-cyan-300"
                  >
                    View Reviews
                  </button>
                </div>

                {isLoading ? (
                  <p className="p-6 text-sm text-slate-400">
                    Loading incident records...
                  </p>
                ) : recentLogs.length === 0 ? (
                  <p className="p-6 text-sm text-slate-400">
                    No incident records found.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead className="bg-[#0b1220] text-xs uppercase text-slate-400">
                        <tr>
                          <th className="px-6 py-4">Incident ID</th>
                          <th className="px-6 py-4">Worker</th>
                          <th className="px-6 py-4">Violation</th>
                          <th className="px-6 py-4">Date</th>
                          <th className="px-6 py-4">Review Status</th>
                        </tr>
                      </thead>

                      <tbody className="divide-y divide-slate-800">
                        {recentLogs.slice(0, 5).map((incident) => (
                          <tr
                            key={incident.id}
                            className="hover:bg-slate-800/40"
                          >
                            <td className="px-6 py-4 text-slate-300">
                              #{incident.id}
                            </td>

                            <td className="px-6 py-4 text-slate-300">
                              {incident.worker_id}
                            </td>

                            <td className="px-6 py-4 text-slate-300">
                              {incident.violation_type}
                            </td>

                            <td className="whitespace-nowrap px-6 py-4 text-slate-400">
                              {formatDate(incident.started_at)}
                            </td>

                            <td className="px-6 py-4">
                              <span className="rounded-full bg-slate-800 px-2.5 py-1 text-xs text-slate-300">
                                {incident.review_status.replaceAll("_", " ")}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "analyze" && (
            <AnalyzePanel
              onAnalysisComplete={refreshOperationalData}
              onUnauthorized={handleLogout}
            />
          )}

          {activeTab === "reviews" && (
            <ReviewQueuePanel
              pendingReviews={pendingReviews}
              recentLogs={recentLogs}
              onRefresh={refreshOperationalData}
              onUnauthorized={handleLogout}
            />
          )}

          {activeTab === "rag" && (
            <RagPolicyPanel onUnauthorized={handleLogout} />
          )}

          {activeTab === "automations" && (
            <AutomationPanel onUnauthorized={handleLogout} />
          )}

          {activeTab === "monitoring" && (
            <MonitoringPanel
              incidents={recentLogs}
              pendingReviews={pendingReviews}
              isLoading={isLoading}
              apiError={apiError}
              onRefresh={refreshOperationalData}
            />
          )}

          {activeTab === "assistant" && <AssistantPanel />}

          {activeTab === "settings" && (
            <Placeholder
              title="Settings"
              description="Workspace and account settings will be added here."
            />
          )}
        </main>
      </div>
    </div>
  );
}

function StatCard({
  title,
  value,
  description,
  color,
}: {
  title: string;
  value: string | number;
  description: string;
  color: string;
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#111c2e] p-5">
      <p className="text-sm text-slate-400">{title}</p>
      <p className={`mt-3 text-3xl font-bold ${color}`}>{value}</p>
      <p className="mt-2 text-xs text-slate-500">{description}</p>
    </div>
  );
}

function Placeholder({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#111c2e] p-8">
      <h2 className="text-lg font-semibold text-white">{title}</h2>
      <p className="mt-2 text-sm text-slate-400">{description}</p>
    </div>
  );
}

function MonitoringPanel({
  incidents,
  pendingReviews,
  isLoading,
  apiError,
  onRefresh,
}: {
  incidents: IncidentRecord[];
  pendingReviews: IncidentRecord[];
  isLoading: boolean;
  apiError: string | null;
  onRefresh: () => void;
}) {
  const confirmed = incidents.filter(
    (item) => item.review_status === "CONFIRMED_VIOLATION"
  ).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-white">
            Safety Monitoring Center
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Incident activity and workplace compliance records.
          </p>
        </div>

        <button
          onClick={onRefresh}
          disabled={isLoading}
          className="rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
        >
          {isLoading ? "Refreshing..." : "Refresh Monitoring"}
        </button>
      </div>

      {apiError && (
        <div className="rounded-lg border border-rose-800 bg-rose-950/30 p-4 text-sm text-rose-300">
          Monitoring data unavailable: {apiError}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <StatCard
          title="Total Incidents"
          value={isLoading ? "..." : incidents.length}
          description="Records received from backend"
          color="text-white"
        />

        <StatCard
          title="Confirmed Violations"
          value={isLoading ? "..." : confirmed}
          description="Human-verified violations"
          color="text-rose-400"
        />

        <StatCard
          title="Pending Reviews"
          value={isLoading ? "..." : pendingReviews.length}
          description="Awaiting human verification"
          color="text-amber-400"
        />
      </div>

      <div className="rounded-xl border border-slate-800 bg-[#111c2e]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 p-5">
          <div>
            <h3 className="font-semibold text-white">
              Monitoring Activity
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Latest incident records from your backend.
            </p>
          </div>

          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs text-emerald-400">
            API Records
          </span>
        </div>

        {isLoading ? (
          <p className="p-6 text-sm text-slate-400">
            Loading monitoring records...
          </p>
        ) : incidents.length === 0 ? (
          <div className="p-10 text-center">
            <p className="font-medium text-white">
              No incident records found
            </p>
            <p className="mt-2 text-sm text-slate-400">
              Records will appear here when available from the backend.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-[#0b1220] text-xs uppercase text-slate-400">
                <tr>
                  <th className="px-5 py-4">Incident</th>
                  <th className="px-5 py-4">Worker</th>
                  <th className="px-5 py-4">Violation</th>
                  <th className="px-5 py-4">Detected At</th>
                  <th className="px-5 py-4">Review Status</th>
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-800">
                {incidents.map((incident) => (
                  <tr
                    key={incident.id}
                    className="transition hover:bg-slate-800/40"
                  >
                    <td className="px-5 py-4 font-medium text-cyan-400">
                      #{incident.id}
                    </td>

                    <td className="px-5 py-4 text-slate-300">
                      {incident.worker_id}
                    </td>

                    <td className="px-5 py-4 text-slate-300">
                      {incident.violation_type}
                    </td>

                    <td className="whitespace-nowrap px-5 py-4 text-slate-400">
                      {formatDate(incident.started_at)}
                    </td>

                    <td className="px-5 py-4">
                      <span className="rounded-full bg-slate-800 px-3 py-1 text-xs text-slate-300">
                        {incident.review_status.replaceAll("_", " ")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-cyan-500/20 bg-cyan-500/5 p-4">
        <p className="text-sm font-medium text-cyan-300">
          Monitoring Information
        </p>
        <p className="mt-1 text-xs leading-6 text-slate-400">
          This dashboard displays incident records received from the backend.
          Live camera streaming is not connected yet.
        </p>
      </div>
    </div>
  );
}

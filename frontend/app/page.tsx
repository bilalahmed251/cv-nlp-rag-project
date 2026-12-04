"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import AnalyzePanel from "@/components/AnalyzePanel";
import AutomationPanel from "@/components/AutomationPanel";
import LoginView from "@/components/LoginView";
import RagPolicyPanel from "@/components/RagPolicyPanel";
import ReviewQueuePanel from "@/components/ReviewQueuePanel";
import {
  clearStoredToken,
  getPendingReviews,
  getRecentLogs,
  getStoredToken,
  IncidentRecord,
} from "@/lib/api";

type TabId = "analyze" | "reviews" | "rag" | "automations";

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

export default function Home() {
  const token = useSyncExternalStore(
    subscribeAuth,
    () => getStoredToken(),
    () => null
  );

  const [activeTab, setActiveTab] = useState<TabId>("analyze");
  const [recentLogs, setRecentLogs] = useState<IncidentRecord[]>([]);
  const [pendingReviews, setPendingReviews] = useState<IncidentRecord[]>([]);

  const handleLogout = useCallback(() => {
    clearStoredToken();
    setRecentLogs([]);
    setPendingReviews([]);
    notifyAuthChange();
  }, []);

  const refreshOperationalData = useCallback(async () => {
    if (!getStoredToken()) return;
    try {
      const [logs, pending] = await Promise.all([
        getRecentLogs(),
        getPendingReviews(),
      ]);
      setRecentLogs(logs);
      setPendingReviews(pending);
    } catch (err) {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        handleLogout();
      }
    }
  }, [handleLogout]);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    Promise.all([getRecentLogs(), getPendingReviews()])
      .then(([logs, pending]) => {
        if (cancelled) return;
        setRecentLogs(logs);
        setPendingReviews(pending);
      })
      .catch((err) => {
        if (!cancelled && err instanceof Error && err.name === "UnauthorizedError") {
          handleLogout();
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token, handleLogout]);

  if (!token) {
    return <LoginView onLoginSuccess={notifyAuthChange} />;
  }

  const confirmedCount = recentLogs.filter(
    (l) => l.review_status === "CONFIRMED_VIOLATION"
  ).length;

  const tabs: { id: TabId; label: string }[] = [
    { id: "analyze", label: "Analyze & Inspect" },
    { id: "reviews", label: `Review Queue (${pendingReviews.length})` },
    { id: "rag", label: "Policy RAG" },
    { id: "automations", label: "Automations" },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <div className="flex items-center gap-2.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
              <h1 className="text-lg font-semibold tracking-tight text-white">
                AI Visual Compliance Console
              </h1>
            </div>
            <p className="text-xs text-slate-400">
              YOLOv8 PPE Vision • Chroma Policy RAG • Multi-Tenant SaaS
            </p>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden gap-3 sm:flex">
              <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs">
                <span className="text-slate-400">Recent Logs:</span>{" "}
                <span className="font-semibold text-white">
                  {recentLogs.length}
                </span>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs">
                <span className="text-slate-400">Pending Review:</span>{" "}
                <span className="font-semibold text-amber-300">
                  {pendingReviews.length}
                </span>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs">
                <span className="text-slate-400">Confirmed:</span>{" "}
                <span className="font-semibold text-rose-300">
                  {confirmedCount}
                </span>
              </div>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-1.5 text-xs font-medium text-slate-200 hover:border-rose-500/50 hover:text-rose-300"
            >
              Sign Out
            </button>
          </div>
        </div>

        <nav className="mx-auto flex max-w-7xl gap-2 overflow-x-auto px-6 pb-3">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`whitespace-nowrap rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
                activeTab === tab.id
                  ? "bg-amber-500 text-slate-950"
                  : "border border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-6">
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
      </main>
    </div>
  );
}

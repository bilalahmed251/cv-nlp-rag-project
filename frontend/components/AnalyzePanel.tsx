"use client";

import Image from "next/image";
import { FormEvent, useEffect, useState } from "react";
import MarkdownReport from "@/components/MarkdownReport";
import { AnalyzeResponse, analyzeImage } from "@/lib/api";

interface AnalyzePanelProps {
  onAnalysisComplete: () => void;
  onUnauthorized: () => void;
}

function detectionTone(label: string): string {
  const text = label.toLowerCase();
  if (text.includes("low confidence")) {
    return "border-amber-500/40 bg-amber-500/10 text-amber-300";
  }
  if (text.includes("without") || text.includes("no ")) {
    return "border-rose-500/40 bg-rose-500/10 text-rose-300";
  }
  return "border-emerald-500/40 bg-emerald-500/10 text-emerald-300";
}

function workerTone(status: string): string {
  if (status.startsWith("VIOLATION")) return "text-rose-400";
  if (status.startsWith("REVIEW")) return "text-amber-400";
  return "text-emerald-400";
}

export default function AnalyzePanel({
  onAnalysisComplete,
  onUnauthorized,
}: AnalyzePanelProps) {
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [userQuery, setUserQuery] = useState(
    "Is this worker compliant with the safety policy?"
  );
  const [safeZoneJson, setSafeZoneJson] = useState("");
  const [blurFaces, setBlurFaces] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  function handleFileChange(selected: File | null) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setFile(selected);
    setPreviewUrl(selected ? URL.createObjectURL(selected) : null);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Select a site image (JPG, PNG, BMP, or WEBP) first.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await analyzeImage(file, userQuery, safeZoneJson, blurFaces);
      setResult(res);
      onAnalysisComplete();
    } catch (err) {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Analysis failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-5"
      >
        <div>
          <h2 className="text-lg font-semibold text-white">
            Site Image Inspection
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Runs YOLOv8 PPE detection, Chroma RAG policy lookup, Gemini
            reasoning, and auto-alerts on violations.
          </p>
        </div>

        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Site Snapshot
          </label>
          <input
            type="file"
            accept=".jpg,.jpeg,.png,.bmp,.webp"
            onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
            className="mt-1.5 block w-full cursor-pointer rounded-lg border border-slate-700 bg-slate-950 p-2 text-xs text-slate-300 file:mr-3 file:rounded-md file:border-0 file:bg-amber-500 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-950 hover:file:bg-amber-400"
          />
        </div>

        {previewUrl && (
          <div className="relative h-52 w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
            <Image
              src={previewUrl}
              alt="Selected site snapshot"
              fill
              unoptimized
              className="object-contain"
            />
          </div>
        )}

        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Compliance Question
          </label>
          <input
            type="text"
            value={userQuery}
            onChange={(e) => setUserQuery(e.target.value)}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-amber-400 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Safe Zone Polygon JSON (Optional)
          </label>
          <input
            type="text"
            value={safeZoneJson}
            onChange={(e) => setSafeZoneJson(e.target.value)}
            placeholder="[[100,100],[300,100],[300,300],[100,300]]"
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-200 placeholder-slate-600 focus:border-amber-400 focus:outline-none"
          />
        </div>

        <label className="flex items-center gap-2.5 text-sm text-slate-300">
          <input
            type="checkbox"
            checked={blurFaces}
            onChange={(e) => setBlurFaces(e.target.checked)}
            className="h-4 w-4 rounded border-slate-700 bg-slate-950 accent-amber-500"
          />
          Enable PII face blurring
        </label>

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={loading}
          className="w-full rounded-lg bg-amber-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-amber-400 disabled:opacity-60"
        >
          {loading ? "Running CV + RAG Analysis..." : "Run Inspection"}
        </button>
      </form>

      <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-7">
        <h2 className="text-lg font-semibold text-white">Inspection Output</h2>

        {!result ? (
          <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-slate-800 text-sm text-slate-500">
            Upload an image and click Run Inspection to view detections and
            policy reasoning.
          </div>
        ) : (
          <div className="space-y-4">
            {result.annotated_image && (
              <div className="relative h-80 w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
                <Image
                  src={result.annotated_image}
                  alt="Inspection result with detection boxes"
                  fill
                  unoptimized
                  className="object-contain"
                />
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              {result.detections.length === 0 ? (
                <span className="rounded-full border border-slate-700 bg-slate-800 px-3 py-1 text-xs text-slate-300">
                  No PPE detections
                </span>
              ) : (
                result.detections.map((d, idx) => (
                  <span
                    key={`${d.object}-${idx}`}
                    className={`rounded-full border px-3 py-1 text-xs font-medium ${detectionTone(d.object)}`}
                  >
                    {d.object} ({d.confidence}%)
                  </span>
                ))
              )}
            </div>

            {result.workers.length > 0 && (
              <div className="grid gap-2 sm:grid-cols-2">
                {result.workers.map((w, idx) => (
                  <div
                    key={`${w.worker_id}-${idx}`}
                    className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-200">
                        Worker {w.worker_id}
                      </span>
                      <span className="text-slate-400">
                        {w.zone || "ACTIVE"}
                      </span>
                    </div>
                    <p
                      className={`mt-1 font-medium ${workerTone(w.status)}`}
                    >
                      {w.status}
                    </p>
                  </div>
                ))}
              </div>
            )}

            {result.incident_ids.length > 0 && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                Logged Incident ID(s): {result.incident_ids.join(", ")} (queued
                for supervisor review
                {result.workers.some((w) => w.status.startsWith("VIOLATION"))
                  ? " & alerts"
                  : "; no alert sent for low-confidence detections"}
                )
              </div>
            )}

            <div className="rounded-xl border border-slate-800 bg-slate-950 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 text-xs text-slate-400">
                <span className="font-medium uppercase tracking-wider">
                  AI Compliance Report
                </span>
                <span>
                  {result.filename}
                  {blurFaces ? " (face blurred)" : ""}
                </span>
              </div>
              <MarkdownReport content={result.report} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

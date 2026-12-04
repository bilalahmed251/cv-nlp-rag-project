"use client";

import { FormEvent, useState } from "react";
import MarkdownReport from "@/components/MarkdownReport";
import { askAgent, uploadPolicy } from "@/lib/api";

interface RagPolicyPanelProps {
  onUnauthorized: () => void;
}

export default function RagPolicyPanel({ onUnauthorized }: RagPolicyPanelProps) {
  const [query, setQuery] = useState(
    "What is the penalty for not wearing a helmet?"
  );
  const [askLoading, setAskLoading] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<{
    report: string;
    retrieved_context: string;
  } | null>(null);

  const [policyFile, setPolicyFile] = useState<File | null>(null);
  const [uploadLoading, setUploadLoading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setAskError(null);
    setAskLoading(true);
    try {
      const res = await askAgent(query, []);
      setAnswer(res);
    } catch (err) {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }
      setAskError(err instanceof Error ? err.message : "Query failed.");
    } finally {
      setAskLoading(false);
    }
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!policyFile) {
      setUploadError("Choose a .pdf or .txt policy file first.");
      return;
    }
    setUploadError(null);
    setUploadMessage(null);
    setUploadLoading(true);
    try {
      const res = await uploadPolicy(policyFile);
      setUploadMessage(
        `Indexed "${res.filename}" for Tenant #${res.tenant_id}.`
      );
      setPolicyFile(null);
    } catch (err) {
      if (err instanceof Error && err.name === "UnauthorizedError") {
        onUnauthorized();
        return;
      }
      setUploadError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploadLoading(false);
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-5">
        <div>
          <h2 className="text-lg font-semibold text-white">
            Tenant Safety Policy Upload
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Upload company-specific PDF or TXT safety manuals. Documents are
            chunked and isolated in ChromaDB by your tenant ID.
          </p>
        </div>

        <form onSubmit={handleUpload} className="space-y-4">
          <input
            type="file"
            accept=".pdf,.txt"
            onChange={(e) => setPolicyFile(e.target.files?.[0] || null)}
            className="block w-full cursor-pointer rounded-lg border border-slate-700 bg-slate-950 p-2 text-xs text-slate-300 file:mr-3 file:rounded-md file:border-0 file:bg-amber-500 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-950 hover:file:bg-amber-400"
          />

          {uploadError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {uploadError}
            </div>
          )}
          {uploadMessage && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
              {uploadMessage}
            </div>
          )}

          <button
            type="submit"
            disabled={uploadLoading}
            className="w-full rounded-lg bg-amber-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-amber-400 disabled:opacity-60"
          >
            {uploadLoading ? "Indexing into ChromaDB..." : "Upload & Reindex"}
          </button>
        </form>
      </div>

      <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-6 lg:col-span-7">
        <div>
          <h2 className="text-lg font-semibold text-white">
            Ask AI Safety Policy Agent (RAG)
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            Queries your tenant&apos;s uploaded policies plus baseline site
            safety rules.
          </p>
        </div>

        <form onSubmit={handleAsk} className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a safety policy question..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-slate-100 focus:border-amber-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={askLoading}
            className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
          >
            {askLoading ? "Thinking..." : "Ask Agent"}
          </button>
        </form>

        {askError && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {askError}
          </div>
        )}

        {answer && (
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950 p-4">
              <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
                Agent Response
              </p>
              <MarkdownReport content={answer.report} />
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
              <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
                Retrieved Policy Snippets
              </p>
              <div className="max-h-64 overflow-y-auto pr-1">
                <MarkdownReport content={answer.retrieved_context} />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}


"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { askAgent } from "@/lib/api";
import {
  ShieldCheck,
  Send,
  Bot,
  User,
  FileText,
  Loader2,
  AlertCircle,
  Sparkles,
} from "lucide-react";

type Message = {
  role: "user" | "assistant";
  content: string;
};

function normalizeMarkdown(value: string) {
  return value
    .replace(/\\\*/g, "*")
    .replace(/&#x20;/g, " ")
    .replace(/\r\n/g, "\n")
    .replace(/\s+\* \*\*/g, "\n\n- **")
    .trim();
}


function AssistantMarkdown({ content }: { content: string }) {
  const formattedContent = normalizeMarkdown(content);

  const sections = formattedContent.split(
    /(?=^\s*(?:[-*]\s*)?\*{0,2}(?:Exemption|Policy Exception|Note)\s*:\*{0,2})/gim
  );

  return (
    <div className="space-y-4 text-sm leading-7 text-slate-300">
      {sections.map((section, index) => {
        const isException =
          /^\s*(?:[-*]\s*)?\*{0,2}(?:Exemption|Policy Exception|Note)\s*:/i.test(
            section
          );

        return (
          <div
            key={index}
            className={
              isException
                ? "rounded-xl border border-amber-500/30 bg-amber-500/10 p-4"
                : ""
            }
          >
            {isException && (
              <div className="mb-2 flex items-center gap-2 text-xs font-bold tracking-wider text-amber-400">
                <AlertCircle className="h-4 w-4" />
                POLICY EXCEPTION
              </div>
            )}

            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                h1: ({ children }) => (
                  <h1 className="mb-3 text-xl font-bold text-white">
                    {children}
                  </h1>
                ),
                h2: ({ children }) => (
                  <h2 className="mb-3 border-b border-slate-700 pb-2 text-lg font-bold text-white">
                    {children}
                  </h2>
                ),
                h3: ({ children }) => (
                  <h3 className="mb-2 mt-4 text-base font-semibold text-cyan-300">
                    {children}
                  </h3>
                ),
                p: ({ children }) => (
                  <p className="mb-2 leading-7 text-slate-300 last:mb-0">
                    {children}
                  </p>
                ),
                ul: ({ children }) => (
                  <ul className="mb-3 ml-5 list-disc space-y-2 marker:text-cyan-400">
                    {children}
                  </ul>
                ),
                ol: ({ children }) => (
                  <ol className="mb-3 ml-5 list-decimal space-y-2 marker:text-cyan-400">
                    {children}
                  </ol>
                ),
                li: ({ children }) => (
                  <li className="pl-1">{children}</li>
                ),
                strong: ({ children }) => (
                  <strong className="font-semibold text-white">
                    {children}
                  </strong>
                ),
                blockquote: ({ children }) => (
                  <blockquote className="my-3 border-l-2 border-amber-400 pl-4 text-slate-300">
                    {children}
                  </blockquote>
                ),
              }}
            >
              {section.trim()}
            </ReactMarkdown>
          </div>
        );
      })}
    </div>
  );
}

export default function AssistantPanel() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [query, setQuery] = useState("");
  const [context, setContext] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSend() {
    const question = query.trim();

    if (!question || loading) return;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: question },
    ]);
    setQuery("");
    setError("");
    setLoading(true);

    try {
      const result = await askAgent(question);

      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: result.report },
      ]);

      setContext(result.retrieved_context || "");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to get a response."
      );
    } finally {
      setLoading(false);
    }
  }

  const suggestions = [
    "What are the mandatory PPE requirements?",
    "Explain the Safe Rest Zone policy.",
    "When are safety goggles required?",
  ];

  return (
    <div className="grid min-h-[650px] grid-cols-1 gap-5 xl:grid-cols-[1fr_300px]">
      <section className="flex min-h-[650px] flex-col overflow-hidden rounded-2xl border border-slate-700 bg-[#111c2e]">
        <div className="flex items-center gap-3 border-b border-slate-700 px-5 py-4">
          <div className="rounded-xl bg-cyan-500/10 p-2">
            <ShieldCheck className="h-6 w-6 text-cyan-400" />
          </div>
          <div>
            <h2 className="font-semibold text-white">AI Safety Assistant</h2>
            <p className="text-xs text-slate-400">
              Workplace safety policy intelligence
            </p>
          </div>
          <div className="ml-auto flex items-center gap-2 text-xs text-emerald-400">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            Assistant
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {messages.length === 0 && (
            <div className="mx-auto mt-12 max-w-lg text-center">
              <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-cyan-500/10">
                <Sparkles className="h-8 w-8 text-cyan-400" />
              </div>

              <h3 className="text-xl font-semibold text-white">
                Workplace Safety Intelligence
              </h3>

              <p className="mt-2 text-sm leading-6 text-slate-400">
                Ask questions about company safety policies, PPE requirements,
                and workplace compliance procedures.
              </p>

              <div className="mt-7 space-y-2 text-left">
                {suggestions.map((item) => (
                  <button
                    key={item}
                    onClick={() => setQuery(item)}
                    className="w-full rounded-xl border border-slate-700 bg-[#0d1728] px-4 py-3 text-left text-sm text-slate-300 transition hover:border-cyan-500/50 hover:text-white"
                  >
                    {item}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message, index) => (
            <div
              key={index}
              className={`flex gap-3 ${
                message.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              {message.role === "assistant" && (
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-cyan-500/10">
                  <Bot className="h-5 w-5 text-cyan-400" />
                </div>
              )}

              <div
                className={`max-w-[90%] rounded-2xl p-4 ${
                  message.role === "user"
                    ? "bg-cyan-600 text-white"
                    : "w-full border border-slate-700 bg-[#0d1728]"
                }`}
              >
                {message.role === "assistant" ? (
                  <div>
                    <div className="mb-3 flex items-center gap-2 border-b border-slate-700 pb-3 text-xs font-semibold uppercase tracking-wider text-cyan-400">
                      <FileText className="h-4 w-4" />
                      Safety Policy Response
                    </div>
                    <AssistantMarkdown content={message.content} />
                  </div>
                ) : (
                  <div className="flex items-start gap-2 text-sm leading-6">
                    <User className="mt-1 h-4 w-4 shrink-0" />
                    <span>{message.content}</span>
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="flex items-center gap-3 text-sm text-cyan-400">
              <Loader2 className="h-5 w-5 animate-spin" />
              Analyzing safety policy...
            </div>
          )}

          {error && (
            <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {error}
            </div>
          )}
        </div>

        <div className="border-t border-slate-700 p-4">
          <div className="flex items-end gap-3 rounded-xl border border-slate-700 bg-[#0d1728] p-2">
            <textarea
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder="Ask a workplace safety question..."
              rows={2}
              className="max-h-32 min-h-[45px] flex-1 resize-none bg-transparent px-3 py-2 text-sm text-white outline-none placeholder:text-slate-500"
            />

            <button
              onClick={handleSend}
              disabled={!query.trim() || loading}
              className="rounded-lg bg-cyan-600 p-3 text-white transition hover:bg-cyan-500 disabled:cursor-not-allowed disabled:opacity-40"
              aria-label="Send message"
            >
              <Send className="h-5 w-5" />
            </button>
          </div>
          <p className="mt-2 text-center text-xs text-slate-500">
            AI-generated guidance. Always follow approved company safety procedures.
          </p>
        </div>
      </section>

      <aside className="h-fit rounded-2xl border border-slate-700 bg-[#111c2e] p-5">
        <div className="mb-4 flex items-center gap-2">
          <FileText className="h-5 w-5 text-cyan-400" />
          <h3 className="font-semibold text-white">Retrieved Policy Context</h3>
        </div>

        {context ? (
          <p className="whitespace-pre-wrap text-sm leading-6 text-slate-400">
            {context}
          </p>
        ) : (
          <p className="text-sm leading-6 text-slate-500">
            Relevant policy information will appear here when you ask a question.
          </p>
        )}
      </aside>
    </div>
  );
}

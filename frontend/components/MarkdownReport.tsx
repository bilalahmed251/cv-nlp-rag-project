
"use client";

import React from "react";

interface MarkdownReportProps {
  content?: string | null;
}

function renderInline(text: string): React.ReactNode[] {
  const tokens: React.ReactNode[] = [];
  const pattern =
    /([A-Za-z0-9]+(?:_[A-Za-z0-9]+)+|\*\*[^*]+\*\*|\*[^*]+\*|_[^_]+_|`[^`]+`)/g;

  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push(text.slice(lastIndex, match.index));
    }

    const raw = match[0];

    if (raw.startsWith("**") && raw.endsWith("**")) {
      tokens.push(
        <strong key={key++} className="font-semibold text-white">
          {raw.slice(2, -2)}
        </strong>
      );
    } else if (
      (raw.startsWith("*") && raw.endsWith("*")) ||
      (raw.startsWith("_") && raw.endsWith("_"))
    ) {
      tokens.push(
        <em key={key++} className="italic text-slate-300">
          {raw.slice(1, -1)}
        </em>
      );
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push(
        <code
          key={key++}
          className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-amber-300"
        >
          {raw.slice(1, -1)}
        </code>
      );
    } else {
      tokens.push(raw);
    }

    lastIndex = match.index + raw.length;
  }

  if (lastIndex < text.length) {
    tokens.push(text.slice(lastIndex));
  }

  return tokens;
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();

  if (!trimmed.includes("|") || !trimmed.includes("-")) return false;

  const cells = trimmed
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());

  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

function parseTableCells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

function parseAlignments(
  separatorLine: string
): ("left" | "center" | "right")[] {
  return parseTableCells(separatorLine).map((cell) => {
    if (cell.startsWith(":") && cell.endsWith(":")) return "center";
    if (cell.endsWith(":")) return "right";
    return "left";
  });
}

export default function MarkdownReport({
  content,
}: MarkdownReportProps) {
  // Prevent crashes when API returns undefined, null, or a non-string value.
  const safeContent = typeof content === "string" ? content : "";
  const lines = safeContent.replace(/\r\n/g, "\n").split("\n");

  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push(<hr key={key++} className="my-3 border-slate-800" />);
      i++;
      continue;
    }

    if (trimmed.startsWith("### ")) {
      blocks.push(
        <h3 key={key++} className="mt-4 text-sm font-semibold text-amber-300">
          {renderInline(trimmed.slice(4))}
        </h3>
      );
      i++;
      continue;
    }

    if (trimmed.startsWith("## ")) {
      blocks.push(
        <h2
          key={key++}
          className="mt-5 border-b border-slate-800 pb-1.5 text-base font-semibold text-white"
        >
          {renderInline(trimmed.slice(3))}
        </h2>
      );
      i++;
      continue;
    }

    if (trimmed.startsWith("# ")) {
      blocks.push(
        <h1 key={key++} className="text-lg font-bold tracking-tight text-white">
          {renderInline(trimmed.slice(2))}
        </h1>
      );
      i++;
      continue;
    }

    // Markdown table
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      const headers = parseTableCells(line);
      const alignments = parseAlignments(lines[i + 1]);

      i += 2;

      const rows: string[][] = [];

      while (i < lines.length && lines[i].trim().includes("|")) {
        rows.push(parseTableCells(lines[i]));
        i++;
      }

      blocks.push(
        <div
          key={key++}
          className="my-3 overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60"
        >
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                {headers.map((h, idx) => (
                  <th
                    key={idx}
                    className={`px-3 py-2 font-semibold ${
                      alignments[idx] === "center"
                        ? "text-center"
                        : alignments[idx] === "right"
                          ? "text-right"
                          : "text-left"
                    }`}
                  >
                    {renderInline(h)}
                  </th>
                ))}
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-800/70 text-slate-200">
              {rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {headers.map((_, cIdx) => (
                    <td
                      key={cIdx}
                      className={`px-3 py-2 ${
                        alignments[cIdx] === "center"
                          ? "text-center"
                          : alignments[cIdx] === "right"
                            ? "text-right"
                            : "text-left"
                      }`}
                    >
                      {renderInline(row[cIdx] || "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );

      continue;
    }

    // Blockquote
    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];

      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }

      blocks.push(
        <blockquote
          key={key++}
          className="my-2.5 rounded-r-lg border-l-2 border-amber-500 bg-slate-900/70 px-3.5 py-2 text-xs leading-relaxed text-slate-200"
        >
          {renderInline(quoteLines.join(" "))}
        </blockquote>
      );

      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];

      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i++;
      }

      blocks.push(
        <ol
          key={key++}
          className="my-2 list-decimal space-y-1.5 pl-5 text-sm text-slate-200"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ol>
      );

      continue;
    }

    // Unordered list
    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = [];

      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ""));
        i++;
      }

      blocks.push(
        <ul
          key={key++}
          className="my-2 list-disc space-y-1.5 pl-5 text-sm text-slate-200"
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ul>
      );

      continue;
    }

    // Paragraph
    const paraLines: string[] = [];

    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !lines[i].trim().startsWith("#") &&
      !lines[i].trim().startsWith(">") &&
      !/^(-{3,}|\*{3,}|_{3,})$/.test(lines[i].trim()) &&
      !/^(\d+\.|[-*])\s+/.test(lines[i].trim())
    ) {
      paraLines.push(lines[i].trim());
      i++;
    }

    blocks.push(
      <p key={key++} className="my-1.5 text-sm leading-relaxed text-slate-200">
        {renderInline(paraLines.join(" "))}
      </p>
    );
  }

  return <div className="space-y-1">{blocks}</div>;
}

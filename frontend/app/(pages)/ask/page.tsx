"use client";
import { useState } from "react";
import { api, getWorkspaceId, type AskResult } from "@/lib/api";
import CitationList from "@/components/CitationList";

export default function AskPage() {
  const [q, setQ] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Select a workspace first (top bar)."); return; }
    if (!q.trim()) return;
    setLoading(true); setError(null);
    try {
      setResult(await api<AskResult>(`/api/v1/workspaces/${ws}/brain/ask`, {
        method: "POST", body: JSON.stringify({ question: q }),
      }));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Ask AI</h1>
      <p className="text-sm text-muted">Answers come from your company&apos;s uploaded documents, with citations. No document, no answer — the Brain never invents company facts.</p>
      <div className="flex gap-2">
        <input className="flex-1" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Ask about your company…" onKeyDown={(e) => { if (e.key === "Enter") ask(); }} />
        <button onClick={ask} disabled={loading || !q.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Ask</button>
      </div>
      {loading && <p className="text-sm text-muted">Searching company knowledge…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {result && (
        <div className="space-y-4">
          <div className="border border-line rounded-lg p-4 bg-white">
            <div className="text-xs text-muted mb-2">Answered by {result.provider} / {result.model}</div>
            <p className="text-sm whitespace-pre-wrap">{result.answer}</p>
          </div>
          <div>
            <h2 className="font-medium mb-2">Sources</h2>
            <CitationList citations={result.citations} />
          </div>
        </div>
      )}
    </div>
  );
}

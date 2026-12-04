"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";

interface DecisionItem { id: string; task_id: string | null; title: string; options: unknown[]; evidence: unknown[]; decision: string; decided_by: string; confidence: number | null; risk: string; status: string; created_at: string; }

export default function DecisionsPage() {
  const [items, setItems] = useState<DecisionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Select a workspace first (top bar)."); setLoading(false); return; }
    try { setItems(await api<DecisionItem[]>(`/api/v1/workspaces/${ws}/decisions`)); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function decide(id: string, decision: "approve" | "reject") {
    const ws = getWorkspaceId();
    if (!ws) return;
    await api(`/api/v1/workspaces/${ws}/decisions/${id}`, { method: "POST", body: JSON.stringify({ decision }) });
    await load();
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Decisions</h1>
      <p className="text-sm text-muted">Every orchestrated choice is recorded: options considered, evidence cited, the decision, who or what made it (agent vs human), confidence, risk and outcome. High-risk decisions always need a human; low-risk ones are auto-approved only if your autonomy policy allows it.</p>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {!loading && items.length === 0 && !error && <p className="text-sm text-muted">No decisions recorded yet. Delegate a task and the orchestrator will log its plan as a decision.</p>}
      <div className="space-y-3">
        {items.map((d) => (
          <div key={d.id} className="border border-line rounded-lg p-4 bg-white">
            <div className="flex justify-between gap-3">
              <div className="font-medium">{d.title}</div>
              <span className="text-xs px-2 py-1 rounded-full bg-neutral-100 shrink-0">{d.status} · {d.risk} risk</span>
            </div>
            <p className="text-sm mt-2"><strong>Decision:</strong> {d.decision}</p>
            <p className="text-sm text-muted">Made by {d.decided_by}{d.confidence !== null ? ` · confidence ${d.confidence}` : ""} · {new Date(d.created_at).toLocaleString()}</p>
            <details className="text-sm mt-2"><summary className="cursor-pointer">Options &amp; evidence</summary>
              <pre className="text-xs bg-surface border border-line rounded p-2 mt-2 overflow-auto">{JSON.stringify({ options: d.options, evidence: d.evidence }, null, 2)}</pre>
            </details>
            {d.status === "pending" && (
              <div className="flex gap-2 mt-3">
                <button onClick={() => decide(d.id, "approve")} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Approve</button>
                <button onClick={() => decide(d.id, "reject")} className="border border-line text-sm px-3 py-1.5 rounded-md">Reject</button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

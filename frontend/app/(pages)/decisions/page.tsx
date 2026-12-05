"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";
import { EmptyState, PageHeader, StatCard, StatusBadge } from "@/components/ui";

interface DecisionItem { id: string; task_id: string | null; title: string; options: unknown[]; evidence: unknown[]; decision: string; decided_by: string; confidence: number | null; risk: string; status: string; created_at: string; }

export default function DecisionsPage() {
  const [items, setItems] = useState<DecisionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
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
      <PageHeader eyebrow="Work" title="Decisions" intro="Every choice the Brain made while doing a job — options, evidence, confidence, and who made the call. Risky choices always wait for a person." />
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="Choices recorded" value={`${items.length}`} />
        <StatCard label="Waiting for you" value={`${items.filter((d) => d.status === "pending").length}`} />
        <StatCard label="High risk" value={`${items.filter((d) => d.risk === "high").length}`} sub="Always need a person" />
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {!loading && items.length === 0 && !error && <EmptyState title="No choices recorded yet" body="Give the Brain a job and it will write down the choices it makes while doing it." actionHref="/tasks" actionLabel="Give it a job" />}
      <div className="space-y-3">
        {items.map((d) => (
          <div key={d.id} className="card p-4">
            <div className="flex justify-between gap-3">
              <div className="font-medium">{d.title}</div>
              <span className="shrink-0 flex gap-1"><StatusBadge status={d.status} /><StatusBadge status={`${d.risk} risk`} /></span>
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

"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type AgentItem } from "@/lib/api";
import { humanize, titleCase } from "@/components/plain";

export default function AgentsPage() {
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    api<AgentItem[]>(`/api/v1/workspaces/${ws}/agents`)
      .then(setAgents).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, []);
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">AI Agents</h1>
      <p className="text-sm text-muted">Fifteen specialist helpers, one for each part of the company — Finance, HR, Sales and so on. Each one knows its own job and shares the same documents, rules and memory as the rest. All 15 are working.</p>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-2 gap-3">
        {agents.map((a) => (
          <div key={a.id} className="border border-line rounded-lg p-4 bg-white">
            <div className="flex justify-between items-start">
              <div className="font-medium">{a.name}</div>
              <span className={`text-xs px-2 py-1 rounded-full ${a.status === "implemented" ? "bg-neutral-900 text-white" : "bg-neutral-100 text-neutral-600"}`}>{a.status}</span>
            </div>
            <ul className="text-sm text-muted mt-2 list-disc pl-4">{a.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul>
            <div className="text-xs text-muted mt-2">Can do: {a.tools.map(humanize).join(", ")} · Usually answers with: {titleCase(a.model_preference)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

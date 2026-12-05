"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type AgentItem } from "@/lib/api";
import { humanize, titleCase } from "@/components/plain";
import { PageHeader, StatCard } from "@/components/ui";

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
      <PageHeader eyebrow="Knowledge" title="AI Agents" intro="Fifteen specialist helpers, one for each part of the company — Finance, HR, Sales and so on. Each knows its own job and shares the same documents, rules and memory." />
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="Specialist agents" value={`${agents.length}`} />
        <StatCard label="Working now" value={`${agents.filter((a) => a.status === "implemented").length}`} />
        <StatCard label="Teams covered" value="15" sub="Finance · HR · Sales · and more" />
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-2 gap-3">
        {agents.map((a) => (
          <div key={a.id} className="card p-4">
            <div className="flex justify-between items-start gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span className="w-8 h-8 shrink-0 inline-flex items-center justify-center bg-ink text-white rounded-full text-sm font-medium" aria-hidden="true">{a.name.charAt(0)}</span>
                <span className="font-medium">{a.name}</span>
              </div>
              <span className={`text-xs px-2 py-1 rounded-full shrink-0 ${a.status === "implemented" ? "bg-neutral-900 text-white" : "bg-neutral-100 text-neutral-600"}`}>{a.status}</span>
            </div>
            <ul className="text-sm text-muted mt-2 list-disc pl-4">{a.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul>
            <div className="text-xs text-muted mt-2">Can do: {a.tools.map(humanize).join(", ")} · Usually answers with: {titleCase(a.model_preference)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

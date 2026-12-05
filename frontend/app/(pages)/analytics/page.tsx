"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";
import { LoadingSkeleton, PageHeader, SectionHeading, StatCard } from "@/components/ui";

type Kpi = { name: string; label: string; value: number | null; unit: string; trend: string; source: string; rows: number | null; previous_value?: number };
type Monitor = { id: string; name: string; kind: string; threshold: number | null; enabled: boolean; last_run_at: string | null; last_value: number | null };
type EvalHistory = { eval_runs: { id: string; task_type: string; provider: string; accuracy: number | null; status: string }[]; recommendations: { id: string; kind: string; detail: string; status: string }[] };

export default function AnalyticsPage() {
  const [kpis, setKpis] = useState<Kpi[]>([]);
  const [note, setNote] = useState("");
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [history, setHistory] = useState<EvalHistory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    Promise.all([
      api<{ kpis: Kpi[]; note: string }>(`/api/v1/workspaces/${ws}/autonomy/analytics/kpis`),
      api<Monitor[]>(`/api/v1/workspaces/${ws}/autonomy/monitors`),
      api<EvalHistory>(`/api/v1/workspaces/${ws}/autonomy/eval/history`),
    ]).then(([k, m, h]) => { setKpis(k.kpis); setNote(k.note); setMonitors(m); setHistory(h); })
      .catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, []);
  const maxVal = Math.max(1, ...kpis.map((k) => k.value ?? 0));
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Analytics" intro="KPIs computed from your own documents — never invented. Empty when there is no usable data." />
      {loading ? (
        <LoadingSkeleton rows={4} />
      ) : (
        <>
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="KPIs tracked" value={`${kpis.length}`} />
        <StatCard label="Monitors watching" value={`${monitors.filter((m) => m.enabled).length}`} sub={`${monitors.length} total`} />
        <StatCard label="Open recommendations" value={`${history?.recommendations.filter((r) => r.status === "open").length ?? 0}`} sub={`${history?.eval_runs.length ?? 0} eval runs`} />
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      {!loading && !error && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {kpis.map((k) => (
              <div key={k.name} className="border border-line rounded-lg p-4 bg-white">
                <div className="text-xs text-muted">{k.label}</div>
                <div className="text-lg font-semibold mt-1">{k.value === null ? "—" : `${k.value.toLocaleString()} ${k.unit}`}</div>
                <svg width="100%" height="8" className="mt-2"><rect width="100%" height="8" fill="#e5e5e5" rx="4" /><rect width={`${Math.min(100, ((k.value ?? 0) / maxVal) * 100)}%`} height="8" fill="#111" rx="4" /></svg>
                <div className="text-xs text-muted mt-1">{k.trend && k.trend !== "unknown" ? <>Trend: {k.trend}{k.previous_value !== undefined ? ` (was ${k.previous_value})` : ""} · </> : ""}{k.source}</div>
              </div>
            ))}
            {kpis.length === 0 && <p className="text-sm text-muted col-span-4">{note}</p>}
          </div>
          <div className="card p-5">
            <SectionHeading title="Proactive monitors" />
            {monitors.length === 0 && <p className="text-sm text-muted">No monitors yet — create one from the API or the next workflow run.</p>}
            <ul className="text-sm space-y-1">{monitors.map((m) => (
              <li key={m.id}>{m.name} ({m.kind}) — {m.enabled ? "enabled" : "disabled"}{m.last_value !== null ? ` · last value ${m.last_value}` : " · never run"}</li>
            ))}</ul>
          </div>
          <div className="card p-5">
            <SectionHeading title="Continuous evaluation" />
            <p className="text-sm text-muted">Router eval runs: {history?.eval_runs.length ?? 0} · Open recommendations: {history?.recommendations.filter((r) => r.status === "open").length ?? 0}</p>
            <ul className="text-sm space-y-1 mt-2">{(history?.recommendations ?? []).map((r) => (
              <li key={r.id}>{r.kind}: {r.detail} ({r.status})</li>
            ))}</ul>
          </div>
        </>
      )}
        </>
      )}
    </div>
  );
}

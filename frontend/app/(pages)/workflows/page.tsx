"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";
import { PageHeader, SectionHeading, StatCard, StatusBadge } from "@/components/ui";

type Template = { template: string; title: string; departments: string[] };
type Run = { parent: { id: string; title: string; status: string; result: string | null }; children: { id: string; title: string; status: string }[] };

export default function WorkflowsPage() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [running, setRunning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); return; }
    api<Template[]>(`/api/v1/workspaces/${ws}/autonomy/workflows`).then(setTemplates).catch((e) => setError(e.message));
    api<{ parent: Run["parent"]; children: Run["children"] }[]>(`/api/v1/workspaces/${ws}/autonomy/workflows/runs`)
      .then((rs) => setRuns(rs.map((r) => ({ parent: r.parent, children: r.children ?? [] })))).catch(() => undefined);
  };
  useEffect(load, []);
  const run = async (template: string) => {
    const ws = getWorkspaceId();
    if (!ws) return;
    setRunning(template); setError(null);
    try {
      const out = await api<Run>(`/api/v1/workspaces/${ws}/autonomy/workflows/run`, { method: "POST", body: JSON.stringify({ template }) });
      setRuns((prev) => [out, ...prev]);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    setRunning(null);
  };
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Work" title="Workflows" intro="Jobs that run across several teams at once — for example a product launch. Each team gets its own step, and everything comes together into one finished, checked result." />
      <div className="grid grid-cols-2 gap-3">
        <StatCard label="Workflow templates" value={`${templates.length}`} />
        <StatCard label="Runs so far" value={`${runs.length}`} />
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-3 gap-3">
        {templates.map((t) => (
          <div key={t.template} className="card p-4">
            <div className="font-medium">{t.title}</div>
            <div className="flex flex-wrap gap-1 mt-2">{t.departments.map((d) => <span key={d} className="text-xs border border-line rounded-full px-2 py-0.5">{d}</span>)}</div>
            <button className="btn-primary mt-3 !px-3 !py-1.5 disabled:opacity-50" disabled={running === t.template} onClick={() => run(t.template)}>
              {running === t.template ? "Running…" : "Run workflow"}
            </button>
          </div>
        ))}
      </div>
      <section>
        <SectionHeading title="Past runs" />
        {runs.length === 0 && <p className="text-sm text-muted">No workflows run yet. Pick a template above to run one.</p>}
        <div className="space-y-3">
          {runs.map((r) => (
            <div key={r.parent.id} className="card p-4">
              <div className="flex justify-between gap-2"><span className="font-medium">{r.parent.title}</span><StatusBadge status={r.parent.status} /></div>
              <ul className="text-sm text-muted mt-2 space-y-1">{r.children.map((c) => (<li key={c.id} className="flex justify-between gap-2"><span>{c.title}</span><StatusBadge status={c.status} /></li>))}</ul>
              {r.parent.result && <p className="text-sm mt-2 whitespace-pre-wrap border-t border-line pt-2">{r.parent.result}</p>}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";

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
      <h1 className="text-2xl font-semibold tracking-tight">Workflows</h1>
      <p className="text-sm text-muted">Jobs that run across several teams at once — for example a product launch. Each team gets its own step, and everything comes together into one finished, checked result.</p>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-3 gap-3">
        {templates.map((t) => (
          <div key={t.template} className="border border-line rounded-lg p-4 bg-white">
            <div className="font-medium">{t.title}</div>
            <div className="text-xs text-muted mt-1">Departments: {t.departments.join(", ")}</div>
            <button className="mt-3 text-sm bg-neutral-900 text-white px-3 py-1.5 rounded" disabled={running === t.template} onClick={() => run(t.template)}>
              {running === t.template ? "Running…" : "Run workflow"}
            </button>
          </div>
        ))}
      </div>
      <div className="space-y-3">
        {runs.map((r) => (
          <div key={r.parent.id} className="border border-line rounded-lg p-4 bg-white">
            <div className="flex justify-between"><span className="font-medium">{r.parent.title}</span><span className="text-sm">{r.parent.status}</span></div>
            <ul className="text-sm text-muted mt-2 list-disc pl-4">{r.children.map((c) => (<li key={c.id}>{c.title} — {c.status}</li>))}</ul>
            {r.parent.result && <p className="text-sm mt-2 whitespace-pre-wrap">{r.parent.result}</p>}
          </div>
        ))}
      </div>
    </div>
  );
}

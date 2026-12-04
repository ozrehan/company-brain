"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";

interface ProviderInfo { provider: string; model: string; configured: boolean; profile: { cost: number; latency_ms: number; max_context: number; strength: number }; }

export default function ModelsPage() {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [decisions, setDecisions] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [routeResult, setRouteResult] = useState<Record<string, unknown> | null>(null);
  const [catalog, setCatalog] = useState<{ family: string; provider: string; status: string; note: string; provider_configured: boolean; context_tokens?: number; backend?: string; model?: string; dim?: number }[]>([]);
  const [evalRuns, setEvalRuns] = useState<{ task_type: string; provider: string; model: string; accuracy: number | null; latency_ms: number | null; est_cost: number | null; status: string }[]>([]);
  const [evalRunning, setEvalRunning] = useState(false);
  const [evalMsg, setEvalMsg] = useState<string | null>(null);
  const [taskType, setTaskType] = useState("qa");
  const [complexity, setComplexity] = useState(2);
  const [sensitivity, setSensitivity] = useState("internal");

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Select a workspace first (top bar)."); setLoading(false); return; }
    try {
      const data = await api<{ providers: ProviderInfo[]; recent_router_decisions: Record<string, unknown>[] }>(`/api/v1/workspaces/${ws}/models`);
      setProviders(data.providers); setDecisions(data.recent_router_decisions);
      setCatalog(await api(`/api/v1/workspaces/${ws}/models/catalog`));
      setEvalRuns(await api(`/api/v1/workspaces/${ws}/models/eval/runs`));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function preview() {
    const ws = getWorkspaceId();
    if (!ws) return;
    setRouteResult(await api(`/api/v1/workspaces/${ws}/models/route`, {
      method: "POST", body: JSON.stringify({ task_type: taskType, complexity, sensitivity }),
    }));
  }

  async function runEval() {
    const ws = getWorkspaceId();
    if (!ws) return;
    setEvalRunning(true); setEvalMsg(null);
    try {
      const res = await api<{ results: { task_type: string; accuracy: number }[] }>(`/api/v1/workspaces/${ws}/models/eval/run`, { method: "POST" });
      const mean = res.results.reduce((s, r) => s + r.accuracy, 0) / Math.max(res.results.length, 1);
      setEvalMsg(`Eval complete: ${res.results.length} tasks, mean accuracy ${mean.toFixed(2)} (router picked the expected provider + completion succeeded).`);
      setEvalRuns(await api(`/api/v1/workspaces/${ws}/models/eval/runs`));
    } catch (e) { setEvalMsg(e instanceof Error ? e.message : "Eval failed"); }
    finally { setEvalRunning(false); }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Model Intelligence</h1>
      <p className="text-sm text-muted">The router picks a provider by task type, complexity, sensitivity, cost and latency — and falls back when a provider is unavailable. Sensitive data stays on the local provider.</p>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-2 gap-3">
        {providers.map((p) => (
          <div key={p.provider} className="border border-line rounded-lg p-4 bg-white">
            <div className="flex justify-between"><div className="font-medium">{p.provider} <span className="text-muted font-normal">/ {p.model}</span></div>
              <span className={`text-xs px-2 py-1 rounded-full ${p.configured ? "bg-neutral-900 text-white" : "bg-neutral-100"}`}>{p.configured ? "configured" : "not configured"}</span></div>
            <div className="text-xs text-muted mt-2">Relative cost {p.profile.cost} · latency ~{p.profile.latency_ms} ms · context {p.profile.max_context.toLocaleString()} · strength {p.profile.strength}/5</div>
          </div>
        ))}
      </div>
      <div className="border border-line rounded-lg p-4 bg-white">
        <h2 className="font-medium mb-3">Router preview</h2>
        <div className="flex flex-wrap gap-2">
          <select value={taskType} onChange={(e) => setTaskType(e.target.value)}>
            <option value="qa">Q&amp;A</option><option value="classification">Classification</option>
            <option value="extraction">Extraction</option><option value="analysis">Analysis</option><option value="code">Code</option>
          </select>
          <select value={complexity} onChange={(e) => setComplexity(Number(e.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>Complexity {n}</option>)}
          </select>
          <select value={sensitivity} onChange={(e) => setSensitivity(e.target.value)}>
            <option value="public">Public</option><option value="internal">Internal</option>
            <option value="confidential">Confidential</option><option value="restricted">Restricted</option>
          </select>
          <button onClick={preview} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Preview route</button>
        </div>
        {routeResult && <pre className="text-sm bg-surface border border-line rounded p-3 mt-3 overflow-auto">{JSON.stringify(routeResult, null, 2)}</pre>}
      </div>
      {catalog.length > 0 && (
        <div>
          <h2 className="font-medium mb-2">Model family catalog</h2>
          <p className="text-sm text-muted mb-2">All families are registered; only configured providers can run. Licences must be verified before enabling a family. Amazon Ergo launched 1 Dec 2026 and needs AWS Bedrock credentials; it cannot run locally.</p>
          <div className="space-y-2">
            {catalog.map((c) => (
              <div key={c.family} className="border border-line rounded-lg p-3 bg-white text-sm">
                <div className="flex justify-between"><span className="font-medium">{c.family}</span><span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{c.status}</span></div>
                <p className="text-muted mt-1">{c.note}{c.context_tokens ? ` · context ${c.context_tokens.toLocaleString()} tokens` : ""}{c.backend ? ` · embedding backend: ${c.backend} (${c.model}, ${c.dim}-d)` : ""}</p>
              </div>
            ))}
          </div>
        </div>
      )}
      {decisions.length > 0 && (
        <div>
          <h2 className="font-medium mb-2">Recent router decisions</h2>
          <pre className="text-xs bg-surface border border-line rounded p-3 overflow-auto">{JSON.stringify(decisions, null, 2)}</pre>
        </div>
      )}
      <div className="border border-line rounded-lg p-4 bg-white">
        <h2 className="font-medium mb-2">Router evaluation harness</h2>
        <p className="text-sm text-muted mb-3">The same five tasks (classification, extraction, analysis, code, sensitive) are run against each available provider and scored on our own tasks — never on public benchmark scores alone. Accuracy means the router picked the expected provider and the completion succeeded.</p>
        <button onClick={runEval} disabled={evalRunning} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md disabled:opacity-50">{evalRunning ? "Running…" : "Run router eval"}</button>
        {evalMsg && <p className="text-sm mt-2">{evalMsg}</p>}
        {evalRuns.length > 0 && (
          <div className="space-y-2 mt-3">
            {evalRuns.slice(0, 10).map((r, i) => (
              <div key={i} className="text-sm flex justify-between border-b border-line pb-1">
                <span>{r.task_type} · {r.provider} / {r.model}</span>
                <span className="text-muted">acc {r.accuracy ?? "—"} · {r.latency_ms ?? "—"} ms · ${r.est_cost ?? "—"} · {r.status}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

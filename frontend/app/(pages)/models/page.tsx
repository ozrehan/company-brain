"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";
import { HelpHint, Term, humanize, titleCase } from "@/components/plain";
import { PageHeader, SectionHeading, StatCard } from "@/components/ui";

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
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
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
      <PageHeader eyebrow="Admin" title="AI Models" intro="Which AI engine answers you, and why. The Brain picks one per job — by difficulty, privacy, and what is set up. Private data always stays on the built-in model on this server." />
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="AI engines listed" value={`${providers.length}`} />
        <StatCard label="Ready to use now" value={`${providers.filter((p) => p.configured).length}`} sub="The rest need your company's key" />
        <StatCard label="Choices recorded" value={`${decisions.length}`} sub="Recent routing decisions" />
      </div>
      <HelpHint title="Do I need to understand this page?">
        <p>No. Most people never need it. It matters only when your company wants to use an outside AI (such as Claude or Gemini) — that needs an admin to add the company&apos;s key for it.</p>
      </HelpHint>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="grid md:grid-cols-2 gap-3">
        {providers.map((p) => (
          <div key={p.provider} className="border border-line rounded-lg p-4 bg-white">
            <div className="flex justify-between"><div className="font-medium">{p.provider} <span className="text-muted font-normal">/ {p.model}</span></div>
              <span className={`text-xs px-2 py-1 rounded-full ${p.configured ? "bg-neutral-900 text-white" : "bg-neutral-100"}`}>{p.configured ? "Ready to use" : "Not set up yet"}</span></div>
            <div className="text-xs text-muted mt-2">Cost about ${p.profile.cost} per 1,000 words · usually answers in about {p.profile.latency_ms} ms · can read about {Math.round(p.profile.max_context * 0.75).toLocaleString()} words at once · ability {p.profile.strength}/5</div>
          </div>
        ))}
      </div>
      <div className="card p-5">
        <SectionHeading title="Try it: which AI would handle this job?" />
        <p className="text-sm text-muted -mt-1 mb-3">Pick a kind of job, how hard it is, and how private the data is — and see which AI the Brain would choose, and why.</p>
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
        {routeResult && (
          <div className="text-sm bg-surface border border-line rounded p-3 mt-3 space-y-1">
            <p>For this job the Brain would use <strong>{titleCase(String((routeResult as Record<string, unknown>).provider ?? ""))}</strong> ({String((routeResult as Record<string, unknown>).model ?? "")}).</p>
            <p className="text-muted">Why: {String((routeResult as Record<string, unknown>).reason ?? "")}</p>
            <p className="text-muted">If that one is unavailable, it would try: {Array.isArray((routeResult as Record<string, unknown>).fallback) ? ((routeResult as Record<string, unknown>).fallback as unknown[]).map((f) => humanize(String(f))).join(", ") || "nothing — it would say so" : "nothing — it would say so"}. Estimated cost about ${Number((routeResult as Record<string, unknown>).est_cost ?? 0)} · about {Number((routeResult as Record<string, unknown>).est_latency_ms ?? 0)} ms.</p>
          </div>
        )}
      </div>
      {catalog.length > 0 && (
        <div>
          <SectionHeading title="All AI models the Brain knows about" />
          <p className="text-sm text-muted -mt-1 mb-2">Every model is listed here, but only the ones marked “Ready to use” can actually run. Amazon Ergo needs your company&apos;s Amazon Bedrock details and cannot run on this server.</p>
          <div className="space-y-2">
            {catalog.map((c) => (
              <div key={c.family} className="border border-line rounded-lg p-3 bg-white text-sm">
                <div className="flex justify-between"><span className="font-medium">{c.family}</span><span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{c.status}</span></div>
                <p className="text-muted mt-1">{c.family.includes("Embeddings") ? "How the Brain finds passages that match your question." : c.note}{c.context_tokens ? ` · can read about ${Math.round(c.context_tokens * 0.75).toLocaleString()} words at once` : ""}</p>
              </div>
            ))}
          </div>
        </div>
      )}
      {decisions.length > 0 && (
        <div>
          <SectionHeading title="Recent choices the Brain made" />
          <div className="space-y-2">
            {decisions.slice(0, 10).map((d, i) => {
              const r = d as Record<string, unknown>;
              return (
                <div key={i} className="text-sm border-b border-line pb-2 flex justify-between gap-3">
                  <span>{r.task_type ? `${humanize(String(r.task_type))} · ` : ""}{titleCase(String(r.provider ?? ""))}{r.model ? ` (${String(r.model)})` : ""}</span>
                  <span className="text-muted text-right">{r.reason ? String(r.reason) : ""}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
      <div className="card p-5">
        <SectionHeading title="Test: does the Brain pick the right AI?" />
        <p className="text-sm text-muted -mt-1 mb-3">Five jobs are tried against each available AI and scored on your own jobs — never on anyone else&apos;s marketing numbers. “Right” means it picked the expected AI and the answer worked.</p>
        <button onClick={runEval} disabled={evalRunning} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md disabled:opacity-50">{evalRunning ? "Running…" : "Run the test"}</button>
        {evalMsg && <p className="text-sm mt-2">{evalMsg}</p>}
        {evalRuns.length > 0 && (
          <div className="space-y-2 mt-3">
            {evalRuns.slice(0, 10).map((r, i) => (
              <div key={i} className="text-sm flex justify-between border-b border-line pb-1">
                <span>{humanize(r.task_type)} · {titleCase(r.provider)} / {r.model}</span>
                <span className="text-muted">{r.accuracy != null ? `${Math.round(r.accuracy * 100)}% right` : "—"} · {r.latency_ms ?? "—"} ms · ${r.est_cost ?? "—"} · {r.status}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

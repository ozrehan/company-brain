"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type EvalRunItem, type Metrics } from "@/lib/api";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader } from "@/components/ui";

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="border border-line rounded-lg p-4 bg-white">
      <div className="text-xs text-muted">{label}</div>
      <div className="text-lg font-semibold mt-1">{value}</div>
      {note && <div className="text-xs text-muted mt-1">{note}</div>}
    </div>
  );
}

export default function UsagePage() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [evals, setEvals] = useState<EvalRunItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [m, e] = await Promise.all([
        api<Metrics>(`/api/v1/workspaces/${ws}/admin/metrics`),
        api<EvalRunItem[]>(`/api/v1/workspaces/${ws}/models/eval/runs`),
      ]);
      setMetrics(m); setEvals(e);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load usage"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader title="Usage & Reliability" intro="Real counts from this workspace's database — tasks, jobs, approvals, executions and router decisions. No estimates, no sampled data." />
      {loading && <LoadingSkeleton rows={4} />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && metrics && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <Stat label="Tasks" value={`${metrics.tasks_completed}/${metrics.tasks_total} completed`} note={`${metrics.tasks_failed} failed · ${metrics.tasks_awaiting_approval} awaiting approval`} />
            <Stat label="Task success rate" value={metrics.task_success_rate === null ? "—" : `${(metrics.task_success_rate * 100).toFixed(1)}%`} note="Completed tasks / all tasks" />
            <Stat label="Background jobs" value={`${metrics.jobs_done}/${metrics.jobs_total} done`} note={`${metrics.jobs_dead_letter} dead-letter · ${metrics.jobs_queued} queued`} />
            <Stat label="Verified executions" value={`${metrics.executions_verified}/${metrics.executions_total}`} note={`${metrics.executions_failed} failed · ${metrics.executions_blocked} blocked`} />
            <Stat label="Approvals" value={`${metrics.approvals_pending} pending`} note={`${metrics.approvals_approved} approved of ${metrics.approvals_total} total`} />
            <Stat label="Avg agent step latency" value={metrics.avg_step_latency_ms === null ? "—" : `${metrics.avg_step_latency_ms} ms`} note={`${metrics.steps_total} steps · ${metrics.steps_retried} retried`} />
            <Stat label="Open alerts" value={`${metrics.alerts_open}`} note={`${metrics.alerts_total} total · ${metrics.monitors_enabled}/${metrics.monitors_total} monitors enabled`} />
            <Stat label="Audit events" value={`${metrics.audit_events}`} note={`${metrics.eval_recommendations_open} eval recommendations open`} />
          </div>

          <div className="border border-line rounded-lg p-4 bg-white">
            <h2 className="font-medium mb-2">Model routing</h2>
            <p className="text-sm text-muted">
              {metrics.router_decisions_recorded} router decisions recorded in this session. By provider:{" "}
              {Object.keys(metrics.router_decisions_by_provider).length === 0
                ? "none yet — ask a question and the router records its choice."
                : Object.entries(metrics.router_decisions_by_provider).map(([p, n]) => `${p}: ${n}`).join(" · ")}
            </p>
            <p className="text-sm text-muted mt-2">
              Cost: no billing is tracked here. The live deployment runs on the local extractive provider unless
              API keys are configured — cloud providers (Ergo, Claude, Gemini, OpenAI) only run when their keys are
              added as server environment variables, and their spend is billed by those providers, not by Company Brain.
            </p>
          </div>

          <div className="border border-line rounded-lg p-4 bg-white">
            <h2 className="font-medium mb-2">Router evaluation runs</h2>
            {evals.length === 0 ? (
              <EmptyState title="No evaluation runs yet" body="Run a router evaluation from the Model Intelligence page and the results will appear here." actionHref="/models" actionLabel="Open Model Intelligence" />
            ) : (
              <ul className="text-sm space-y-2">
                {evals.slice(0, 20).map((r, i) => (
                  <li key={i} className="border-b border-line pb-2 flex flex-wrap justify-between gap-2">
                    <span>{r.task_type} · {r.provider} / {r.model}</span>
                    <span className="text-muted">accuracy {r.accuracy ?? "—"} · {r.latency_ms ?? "—"} ms · {r.status} · {new Date(r.created_at).toLocaleDateString()}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  );
}

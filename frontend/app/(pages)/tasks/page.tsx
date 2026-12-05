"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type TaskItem } from "@/lib/api";
import TaskCard from "@/components/TaskCard";
import { HelpHint, jobKindWords, statusWords } from "@/components/plain";
import { LoadingSkeleton, PageHeader, SectionHeading, StatCard } from "@/components/ui";

interface JobItem { id: string; kind: string; ref_id: string | null; status: string; attempts: number; error: string | null; created_at: string; }
interface ExecutionItem { id: string; action: string; status: string; delivery: string | null; artefact_path: string | null; artefact_kind: string | null; verified: boolean; }

export default function TasksPage() {
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [executions, setExecutions] = useState<ExecutionItem[]>([]);
  const [objective, setObjective] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [asyncMode, setAsyncMode] = useState(false);
  const [view, setView] = useState<"list" | "board">("list");

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [t, j, e] = await Promise.all([
        api<TaskItem[]>(`/api/v1/workspaces/${ws}/tasks`),
        api<JobItem[]>(`/api/v1/workspaces/${ws}/jobs`),
        api<ExecutionItem[]>(`/api/v1/workspaces/${ws}/admin/executions`),
      ]);
      setTasks(t); setJobs(j); setExecutions(e);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  // Live status: poll while any task/job is still active.
  useEffect(() => { load(); }, []);
  useEffect(() => {
    const active = tasks.some((t) => ["pending", "running"].includes(t.status))
      || jobs.some((j) => ["queued", "running"].includes(j.status));
    if (!active) return;
    const id = setInterval(load, 2000);
    return () => clearInterval(id);
  }, [tasks, jobs]);

  async function create() {
    const ws = getWorkspaceId();
    if (!ws || !objective.trim()) return;
    setCreating(true);
    try {
      const path = asyncMode ? `/api/v1/workspaces/${ws}/tasks/async` : `/api/v1/workspaces/${ws}/tasks`;
      await api(path, { method: "POST", body: JSON.stringify({ objective }) });
      setObjective(""); await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setCreating(false); }
  }

  // While loading, show skeletons — never zeroed stats. The numbers above
  // are real counts, so showing 0s for ~15s while the free server wakes
  // would look like the company has no jobs at all.
  if (loading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Work" title="Tasks" intro="Jobs you gave the Brain. Each job is broken into steps you can follow — and if a step needs your answer or approval, the job waits for you." />
        <LoadingSkeleton rows={5} />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Work" title="Tasks" intro="Jobs you gave the Brain. Each job is broken into steps you can follow — and if a step needs your answer or approval, the job waits for you." />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="Jobs in total" value={`${tasks.length}`} />
        <StatCard label="In progress" value={`${tasks.filter((t) => t.status === "running" || t.status === "pending").length}`} />
        <StatCard label="Waiting for you" value={`${tasks.filter((t) => ["awaiting_approval", "needs_info", "blocked_by_permissions"].includes(t.status)).length}`} />
        <StatCard label="Done" value={`${tasks.filter((t) => ["completed", "partially_completed"].includes(t.status)).length}`} />
      </div>
      <HelpHint title="How giving the Brain a job works" href="/help#delegate">
        <p>Describe the job in one sentence. The Brain does the safe parts itself and asks you before anything risky. If it says “Needs your answer”, it cannot continue until you reply.</p>
      </HelpHint>
      <div className="card p-4 flex gap-2 bg-surface">
        <input className="flex-1 bg-white !rounded-full !px-5" value={objective} onChange={(e) => setObjective(e.target.value)} placeholder="Delegate a task to the Company Brain…" />
        <button onClick={create} disabled={creating || !objective.trim()} className="btn-primary disabled:opacity-50">Create task</button>
      </div>
      <label className="flex items-center gap-2 text-sm text-muted">
        <input type="checkbox" checked={asyncMode} onChange={(e) => setAsyncMode(e.target.checked)} />
        Run in the background — I will come back later (this page updates itself)
      </label>
      {error && <p className="text-sm text-red-700">{error}</p>}
      {tasks.length === 0 && !error && <p className="text-sm text-muted">No jobs yet. Describe one above — for example, “Find out why retention dropped and draft a plan to fix it”.</p>}
      {tasks.length > 0 && (
        <div className="flex gap-2" role="tablist" aria-label="Task view">
          <button role="tab" aria-selected={view === "list"} onClick={() => setView("list")} className={`text-sm px-3 py-1.5 rounded-md border border-line ${view === "list" ? "bg-ink text-white" : "bg-white"}`}>List</button>
          <button role="tab" aria-selected={view === "board"} onClick={() => setView("board")} className={`text-sm px-3 py-1.5 rounded-md border border-line ${view === "board" ? "bg-ink text-white" : "bg-white"}`}>Board</button>
        </div>
      )}
      {view === "list" ? (
        <div className="space-y-3">{tasks.map((t) => <TaskCard key={t.id} task={t} />)}</div>
      ) : (
        <div className="grid md:grid-cols-2 xl:grid-cols-5 gap-3 items-start">
          {[
            { label: "To do", statuses: ["pending"] },
            { label: "In progress", statuses: ["running"] },
            { label: "Waiting", statuses: ["awaiting_approval", "needs_info", "blocked_by_permissions"] },
            { label: "Done", statuses: ["completed", "partially_completed"] },
            { label: "Failed", statuses: ["failed"] },
          ].map((col) => {
            const items = tasks.filter((t) => col.statuses.includes(t.status));
            return (
              <div key={col.label} className="border border-line rounded-lg bg-surface p-3">
                <div className="text-sm font-medium mb-3">{col.label} ({items.length})</div>
                <div className="space-y-2">
                  {items.length === 0 && <p className="text-xs text-muted">No tasks here.</p>}
                  {items.map((t) => (
                    <div key={t.id} className="border border-line rounded-md p-3 bg-white">
                      <div className="font-medium text-sm">{t.title || t.objective}</div>
                      <div className="text-xs text-muted mt-1">{statusWords(t.status)} · {t.steps.length} step(s) · {new Date(t.created_at).toLocaleDateString()}</div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="pt-2"><SectionHeading title="Background work" /></div>
      {jobs.length === 0 && <p className="text-sm text-muted">Nothing running in the background. Jobs you start, document re-reads and automatic checks appear here.</p>}
      <div className="space-y-2">{jobs.map((j) => (
        <div key={j.id} className="border border-line rounded-lg p-3 bg-white text-sm flex justify-between gap-3">
          <span>{jobKindWords(j.kind)} · tried {j.attempts} time(s)</span>
          <span className="text-muted">{statusWords(j.status)}{j.error ? ` — ${j.error.slice(0, 120)}` : ""}</span>
        </div>
      ))}</div>

      <div className="pt-2"><SectionHeading title="What was actually done" /></div>
      {executions.length === 0 && <p className="text-sm text-muted">Nothing done yet. When you approve a risky action, what actually happened is recorded here — with proof — so you can check it.</p>}
      <div className="space-y-2">{executions.map((x) => (
        <div key={x.id} className="border border-line rounded-lg p-3 bg-white text-sm flex justify-between gap-3">
          <span>{x.action.replace(/_/g, " ")} · {x.delivery || "no delivery recorded"} · {x.verified ? "checked and correct" : "not checked"}</span>
          <span className="text-muted">{statusWords(x.status)}{x.artefact_path ? ` · saved at ${x.artefact_path}` : ""}</span>
        </div>
      ))}</div>
    </div>
  );
}

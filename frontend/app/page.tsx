"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, getToken, getWorkspaceId, type ApprovalItem, type DocumentItem, type TaskItem } from "@/lib/api";
import TaskCard from "@/components/TaskCard";
import ApprovalCard from "@/components/ApprovalCard";

export default function Home() {
  const router = useRouter();
  const [command, setCommand] = useState("");
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [health, setHealth] = useState<string>("checking…");
  const [overview, setOverview] = useState<Record<string, number> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [delegating, setDelegating] = useState(false);
  const ws = getWorkspaceId();

  async function load() {
    if (!getToken()) { setError("Not signed in. Go to Onboarding to create an account and workspace."); setLoading(false); return; }
    if (!ws) { setError("No workspace selected. Create one in Onboarding, then pick it in the top bar."); setLoading(false); return; }
    try {
      const [h, d, t, a, o] = await Promise.all([
        fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/health`).then((r) => r.json()),
        api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`),
        api<TaskItem[]>(`/api/v1/workspaces/${ws}/tasks`),
        api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`).catch(() => [] as ApprovalItem[]),
        api<Record<string, number>>(`/api/v1/workspaces/${ws}/admin/overview`),
      ]);
      setHealth(h.status); setDocs(d); setTasks(t); setApprovals(a); setOverview(o);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);

  async function delegate() {
    if (!command.trim() || !ws) return;
    setDelegating(true);
    try {
      const task = await api<TaskItem>(`/api/v1/workspaces/${ws}/tasks`, {
        method: "POST", body: JSON.stringify({ objective: command }),
      });
      setCommand("");
      router.push("/tasks");
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to create task"); }
    finally { setDelegating(false); }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Company Brain</h1>
        <p className="text-muted text-sm mt-1">Your company&apos;s operational intelligence — status, tasks, approvals and knowledge in one place.</p>
      </div>

      <div className="border border-line rounded-lg p-5 bg-surface">
        <label htmlFor="command" className="block text-sm font-medium mb-2">What would you like your company brain to do?</label>
        <div className="flex gap-2">
          <input id="command" className="flex-1 bg-white" value={command} onChange={(e) => setCommand(e.target.value)}
            placeholder="e.g. Find out why customer retention dropped this month and prepare a plan to fix it"
            onKeyDown={(e) => { if (e.key === "Enter") delegate(); }} />
          <button onClick={delegate} disabled={delegating || !command.trim()}
            className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Delegate</button>
          <button onClick={() => router.push("/ask")} className="border border-line text-sm px-4 py-2 rounded-md bg-white">Ask a question</button>
        </div>
        <p className="text-xs text-muted mt-2">Delegating creates a structured task: the orchestrator plans it, agents execute it through the tool broker, and high-risk actions wait for your approval.</p>
      </div>

      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <div className="border border-line rounded-lg p-4 text-sm bg-surface">{error}</div>}

      {!loading && !error && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[
              ["System health", health],
              ["Connected sources", `${docs.length} document(s)`],
              ["Active AI tasks", `${tasks.filter((t) => t.status === "running" || t.status === "pending").length}`],
              ["Awaiting approval", `${approvals.length}`],
            ].map(([label, value]) => (
              <div key={label} className="border border-line rounded-lg p-4 bg-white">
                <div className="text-xs text-muted">{label}</div>
                <div className="text-lg font-semibold mt-1">{value}</div>
              </div>
            ))}
          </div>

          {overview && (
            <div className="border border-line rounded-lg p-4 bg-white text-sm">
              <div className="font-medium mb-2">Knowledge sync status</div>
              <p className="text-muted">{overview.documents} documents indexed · {overview.tasks} tasks recorded · {overview.audit_events} audit events · {overview.pending_approvals} approval(s) pending</p>
            </div>
          )}

          {approvals.length > 0 && (
            <section>
              <h2 className="font-medium mb-3">Tasks awaiting approval</h2>
              <div className="space-y-3">{approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}</div>
            </section>
          )}

          <section>
            <h2 className="font-medium mb-3">Recent company changes</h2>
            {docs.length === 0 ? <p className="text-sm text-muted">No documents uploaded yet. Upload company documents in Company Knowledge.</p> : (
              <ul className="text-sm space-y-1">
                {docs.slice(0, 5).map((d) => <li key={d.id} className="border-b border-line py-2 flex justify-between"><span>{d.filename}</span><span className="text-muted">{d.chunks} chunks · {new Date(d.created_at).toLocaleDateString()}</span></li>)}
              </ul>
            )}
          </section>

          <section>
            <h2 className="font-medium mb-3">Active AI tasks</h2>
            {tasks.length === 0 ? <p className="text-sm text-muted">No tasks yet. Delegate one from the command box above.</p> : (
              <div className="space-y-3">{tasks.slice(0, 3).map((t) => <TaskCard key={t.id} task={t} />)}</div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

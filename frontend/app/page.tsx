"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api, getToken, getWorkspaceId, type AlertItem, type ApprovalItem, type ConversationItem, type DocumentItem, type KpiItem, type MemberItem, type TaskItem } from "@/lib/api";
import TaskCard from "@/components/TaskCard";
import ApprovalCard from "@/components/ApprovalCard";
import { LoadingSkeleton } from "@/components/ui";

export default function Home() {
  const router = useRouter();
  const [command, setCommand] = useState("");
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [health, setHealth] = useState<string>("checking…");
  const [overview, setOverview] = useState<Record<string, number> | null>(null);
  const [kpis, setKpis] = useState<KpiItem[]>([]);
  const [kpiNote, setKpiNote] = useState("");
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [mode, setMode] = useState<"ask" | "delegate">("ask");
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [memberCount, setMemberCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [delegating, setDelegating] = useState(false);
  const ws = getWorkspaceId();

  async function load() {
    if (!getToken()) { setError("Not signed in. Go to Onboarding to create an account and workspace."); setLoading(false); return; }
    if (!ws) { setError("No company space selected yet. Create one in Onboarding and it will be picked for you automatically."); setLoading(false); return; }
    try {
      const [h, d, t, a, o, k, al, c, m] = await Promise.all([
        fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/health`).then((r) => r.json()),
        api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`),
        api<TaskItem[]>(`/api/v1/workspaces/${ws}/tasks`),
        api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`).catch(() => [] as ApprovalItem[]),
        api<Record<string, number>>(`/api/v1/workspaces/${ws}/admin/overview`),
        api<{ kpis: KpiItem[]; note: string }>(`/api/v1/workspaces/${ws}/autonomy/analytics/kpis`).catch(() => ({ kpis: [], note: "" })),
        api<AlertItem[]>(`/api/v1/workspaces/${ws}/autonomy/alerts`).catch(() => [] as AlertItem[]),
        api<ConversationItem[]>(`/api/v1/workspaces/${ws}/brain/conversations`).catch(() => [] as ConversationItem[]),
        api<MemberItem[]>(`/api/v1/workspaces/${ws}/members`).catch(() => [] as MemberItem[]),
      ]);
      setHealth(h.status); setDocs(d); setTasks(t); setApprovals(a); setOverview(o);
      setKpis(k.kpis); setKpiNote(k.note); setAlerts(al.filter((x) => x.status === "open"));
      setConversations(c); setMemberCount(m.length);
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
        <p className="text-muted text-sm mt-1">Your company&apos;s shared memory and helper — ask questions, give it jobs, and find decisions, all in plain English. <Link href="/help" className="underline">New here? Start with the guides</Link></p>
      </div>

      <div className="border border-line rounded-lg p-5 bg-surface">
        <div className="flex gap-2 mb-3" role="tablist" aria-label="Choose what the Brain should do">
          <button role="tab" aria-selected={mode === "ask"} onClick={() => setMode("ask")}
            className={`text-sm px-3 py-1.5 rounded-md ${mode === "ask" ? "bg-ink text-white" : "border border-line bg-white"}`}>Ask a question</button>
          <button role="tab" aria-selected={mode === "delegate"} onClick={() => setMode("delegate")}
            className={`text-sm px-3 py-1.5 rounded-md ${mode === "delegate" ? "bg-ink text-white" : "border border-line bg-white"}`}>Delegate work</button>
        </div>
        <label htmlFor="command" className="block text-sm font-medium mb-2">
          {mode === "ask" ? "Ask about your company — answered from your documents, with citations." : "What would you like your company brain to do?"}
        </label>
        <div className="flex gap-2">
          <input id="command" className="flex-1 bg-white" value={command} onChange={(e) => setCommand(e.target.value)}
            placeholder={mode === "ask" ? "e.g. Why did customer retention drop in Q3?" : "e.g. Find out why customer retention dropped this month and prepare a plan to fix it"}
            onKeyDown={(e) => { if (e.key === "Enter") { if (mode === "ask") router.push(`/ask?q=${encodeURIComponent(command)}`); else delegate(); } }} />
          <button onClick={() => { if (mode === "ask") router.push(`/ask?q=${encodeURIComponent(command)}`); else delegate(); }} disabled={delegating || !command.trim()}
            className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">{mode === "ask" ? "Ask" : "Delegate"}</button>
        </div>
        <p className="text-xs text-muted mt-2">
          {mode === "ask"
            ? "Asking searches your uploaded documents and answers with citations. The Brain never invents company facts."
            : "Delegating gives the Brain a job: it breaks the job into steps, does the safe parts itself, and asks you before anything risky."}
        </p>
      </div>

      {loading && <LoadingSkeleton rows={4} />}
      {error && (
        <div className="border border-line rounded-lg p-4 text-sm bg-surface space-y-3">
          <p>{error}</p>
          <Link href="/onboarding" className="inline-block bg-ink text-white px-4 py-2 rounded-md no-underline">Go to Onboarding</Link>
        </div>
      )}

      {!loading && !error && (
        <>
          {(() => {
            const steps = [
              { label: "Your company space is set up", done: true, href: "/settings", why: "Done — this is your company's private space.", action: "" },
              { label: "Upload your first document", done: docs.length > 0, href: "/knowledge", why: "The Brain can only answer from documents you upload — a handbook, a sales file, a memo.", action: "Upload a document" },
              { label: "Ask your first question", done: conversations.length > 0, href: "/ask", why: "Try “What is our holiday leave policy?” — the answer shows the exact passage it came from.", action: "Ask a question" },
              { label: "Give the Brain its first job", done: tasks.length > 0, href: "/tasks", why: "For example: “Find out why retention dropped and draft a plan to fix it.”", action: "Give it a job" },
              { label: "Add a colleague", done: memberCount > 1, href: "/team", why: "Teammates share the same documents and answers. Only an admin can add people.", action: "Add a colleague" },
            ];
            const doneCount = steps.filter((s) => s.done).length;
            if (doneCount === steps.length) return null;
            return (
              <section className="border border-line rounded-lg p-5 bg-white">
                <h2 className="font-medium text-lg">Your first steps — {doneCount} of {steps.length} done</h2>
                <p className="text-sm text-muted mt-1">Do these once and the Brain becomes useful for the whole company. Each step takes about a minute.</p>
                <ul className="mt-4 space-y-3">
                  {steps.map((s) => (
                    <li key={s.label} className="flex items-start justify-between gap-3 text-sm">
                      <span>
                        <span className={s.done ? "text-muted line-through" : "font-medium"}>{s.done ? "✓ " : "○ "}{s.label}</span>
                        <span className="block text-muted text-xs mt-0.5">{s.why}</span>
                      </span>
                      {!s.done && <Link href={s.href} className="text-sm underline shrink-0 bg-ink text-white px-3 py-1.5 rounded-md no-underline">{s.action}</Link>}
                    </li>
                  ))}
                </ul>
              </section>
            );
          })()}

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[
              ["System health", health],
              ["Documents uploaded", `${docs.length}`],
              ["Jobs in progress", `${tasks.filter((t) => t.status === "running" || t.status === "pending").length}`],
              ["Waiting for your approval", `${approvals.length}`],
            ].map(([label, value]) => (
              <div key={label} className="border border-line rounded-lg p-4 bg-white">
                <div className="text-xs text-muted">{label}</div>
                <div className="text-lg font-semibold mt-1">{value}</div>
              </div>
            ))}
          </div>

          {overview && (
            <div className="border border-line rounded-lg p-4 bg-white text-sm">
              <div className="font-medium mb-2">Your company at a glance</div>
              <p className="text-muted">{overview.documents} documents the Brain can search · {overview.tasks} jobs given · {overview.audit_events} things recorded in the activity log · {overview.pending_approvals} waiting for your approval</p>
            </div>
          )}

          <section>
            <div className="flex items-baseline justify-between mb-3">
              <h2 className="font-medium">Company KPIs</h2>
              <Link href="/analytics" className="text-sm underline">View analytics</Link>
            </div>
            {kpis.length === 0 ? (
              <p className="text-sm text-muted">{kpiNote || "No KPI data yet — upload documents with revenue, pipeline or retention figures and the Brain computes them from your own data."}</p>
            ) : (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {kpis.map((k) => (
                  <div key={k.name} className="border border-line rounded-lg p-4 bg-white">
                    <div className="text-xs text-muted">{k.label}</div>
                    <div className="text-lg font-semibold mt-1">{k.value === null ? "—" : `${k.value.toLocaleString()} ${k.unit}`}</div>
                    <div className="text-xs text-muted mt-1">Trend: {k.trend} · {k.source}</div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {alerts.length > 0 && (
            <section>
              <div className="flex items-baseline justify-between mb-3">
                <h2 className="font-medium">Needs attention ({alerts.length})</h2>
                <Link href="/notifications" className="text-sm underline">All notifications</Link>
              </div>
              <ul className="space-y-2">
                {alerts.slice(0, 3).map((a) => (
                  <li key={a.id} className="border border-line rounded-lg p-3 bg-white text-sm flex justify-between gap-3">
                    <span>{a.message}</span>
                    <span className="text-muted shrink-0">{new Date(a.created_at).toLocaleDateString()}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {approvals.length > 0 && (
            <section>
              <h2 className="font-medium mb-3">Tasks awaiting approval</h2>
              <div className="space-y-3">{approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}</div>
            </section>
          )}

          <section>
            <div className="flex items-baseline justify-between mb-3">
              <h2 className="font-medium">Recent documents</h2>
              <Link href="/knowledge" className="text-sm underline">All documents</Link>
            </div>
            {docs.length === 0 ? <p className="text-sm text-muted">No documents uploaded yet. Upload company documents in Company Knowledge.</p> : (
              <ul className="text-sm space-y-1">
                {docs.slice(0, 5).map((d) => <li key={d.id} className="border-b border-line py-2 flex justify-between"><span>{d.filename}</span><span className="text-muted">{d.chunks} chunks · {new Date(d.created_at).toLocaleDateString()}</span></li>)}
              </ul>
            )}
          </section>

          <section>
            <div className="flex items-baseline justify-between mb-3">
              <h2 className="font-medium">Recent conversations</h2>
              <Link href="/ask" className="text-sm underline">All conversations</Link>
            </div>
            {conversations.length === 0 ? <p className="text-sm text-muted">No conversations yet. Ask the Brain a question from the box above.</p> : (
              <ul className="text-sm space-y-1">
                {conversations.slice(0, 5).map((c) => (
                  <li key={c.id} className="border-b border-line py-2 flex justify-between gap-3">
                    <Link href="/ask" className="truncate hover:underline">{c.title}</Link>
                    <span className="text-muted shrink-0">{new Date(c.created_at).toLocaleDateString()}</span>
                  </li>
                ))}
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

"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api, getToken, getWorkspaceId, type AlertItem, type ApprovalItem, type ConversationItem, type DocumentItem, type KpiItem, type MemberItem, type TaskItem } from "@/lib/api";
import TaskCard from "@/components/TaskCard";
import ApprovalCard from "@/components/ApprovalCard";
import { LoadingSkeleton, SectionHeading, StatCard } from "@/components/ui";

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
      await api<TaskItem>(`/api/v1/workspaces/${ws}/tasks`, {
        method: "POST", body: JSON.stringify({ objective: command }),
      });
      setCommand("");
      router.push("/tasks");
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to create task"); }
    finally { setDelegating(false); }
  }

  function runCommand() {
    if (!command.trim()) return;
    if (mode === "ask") router.push(`/ask?q=${encodeURIComponent(command)}`);
    else delegate();
  }

  const steps = [
    { label: "Your company space is set up", done: true, href: "/settings", why: "Done — this is your company's private space.", action: "" },
    { label: "Upload your first document", done: docs.length > 0, href: "/knowledge", why: "The Brain can only answer from documents you upload — a handbook, a sales file, a memo.", action: "Upload a document" },
    { label: "Ask your first question", done: conversations.length > 0, href: "/ask", why: "Try “What is our holiday leave policy?” — the answer shows the exact passage it came from.", action: "Ask a question" },
    { label: "Give the Brain its first job", done: tasks.length > 0, href: "/tasks", why: "For example: “Find out why retention dropped and draft a plan to fix it.”", action: "Give it a job" },
    { label: "Add a colleague", done: memberCount > 1, href: "/team", why: "Teammates share the same documents and answers. Only an admin can add people.", action: "Add a colleague" },
  ];
  const doneCount = steps.filter((s) => s.done).length;

  return (
    <div className="space-y-8">
      {/* Copilot / Glean home: one greeting, one big command bar — Ask or
          Delegate in the same place, like Copilot's Chat + Cowork. */}
      <div className="pt-2 md:pt-4">
        <p className="eyebrow">Home</p>
        <h1 className="display text-3xl md:text-5xl mt-2">What do you need from your company today?</h1>
        <p className="text-muted text-sm mt-2 max-w-2xl">
          Ask a question answered from your documents, with citations — or give the Brain a job and it does the safe parts itself.
          <Link href="/help" className="underline ml-1">New here? Start with the guides</Link>
        </p>
      </div>

      <div className="card p-5 md:p-6 bg-surface">
        <div className="flex gap-2 mb-4" role="tablist" aria-label="Choose what the Brain should do">
          <button role="tab" aria-selected={mode === "ask"} onClick={() => setMode("ask")}
            className={`text-sm px-4 py-2 rounded-full ${mode === "ask" ? "bg-brand text-white shadow-soft" : "border border-line bg-white"}`}>Ask a question</button>
          <button role="tab" aria-selected={mode === "delegate"} onClick={() => setMode("delegate")}
            className={`text-sm px-4 py-2 rounded-full ${mode === "delegate" ? "bg-brand text-white shadow-soft" : "border border-line bg-white"}`}>Delegate work</button>
        </div>
        <label htmlFor="command" className="block text-sm font-medium mb-2">
          {mode === "ask" ? "Ask about your company — answered from your documents, with citations." : "What would you like your company brain to do?"}
        </label>
        <div className="flex gap-2">
          <input id="command" className="flex-1 bg-white !rounded-full !px-5 !py-3" value={command} onChange={(e) => setCommand(e.target.value)}
            placeholder={mode === "ask" ? "e.g. Why did customer retention drop in Q3?" : "e.g. Find out why customer retention dropped this month and prepare a plan to fix it"}
            onKeyDown={(e) => { if (e.key === "Enter") runCommand(); }} />
          <button onClick={runCommand} disabled={delegating || !command.trim()}
            className="btn-primary disabled:opacity-50">{mode === "ask" ? "Ask" : "Delegate"}</button>
        </div>
        <p className="text-xs text-muted mt-3">
          {mode === "ask"
            ? "Asking searches your uploaded documents and answers with citations. The Brain never invents company facts."
            : "Delegating gives the Brain a job: it breaks the job into steps, does the safe parts itself, and asks you before anything risky."}
        </p>
      </div>

      {loading && <LoadingSkeleton rows={4} />}
      {error && (
        <div className="card p-5 bg-surface space-y-3">
          <p className="text-sm">{error}</p>
          <Link href="/onboarding" className="btn-primary inline-block">Go to Onboarding</Link>
        </div>
      )}

      {!loading && !error && (
        <>
          {/* Glean-style stat strip: large real numbers, plain labels. */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <StatCard label="System health" value={health} sub="Backend status, checked just now" />
            <StatCard label="Documents the Brain can search" value={`${docs.length}`} sub={overview ? `${overview.audit_events} ${overview.audit_events === 1 ? "thing" : "things"} recorded in the activity log` : undefined} />
            <StatCard label="Jobs in progress" value={`${tasks.filter((t) => t.status === "running" || t.status === "pending").length}`} sub={`${tasks.length} jobs given in total`} />
            <StatCard label="Waiting for your approval" value={`${approvals.length}`} sub="Nothing risky happens without you" />
          </div>

          <div className="grid lg:grid-cols-3 gap-6 items-start">
            {/* Main column — pick up where you left off (Copilot Home). */}
            <div className="lg:col-span-2 space-y-8">
              <section>
                <SectionHeading title="Company KPIs" href="/analytics" linkLabel="View analytics" />
                {kpis.length === 0 ? (
                  <p className="text-sm text-muted">{kpiNote || "No KPI data yet — upload documents with revenue, pipeline or retention figures and the Brain computes them from your own data."}</p>
                ) : (
                  <div className="grid grid-cols-2 gap-3">
                    {kpis.map((k) => (
                      <StatCard key={k.name} label={k.label} value={k.value === null ? "—" : `${k.value.toLocaleString()} ${k.unit}`} sub={k.trend && k.trend !== "unknown" ? `Trend: ${k.trend} · ${k.source}` : k.source} />
                    ))}
                  </div>
                )}
              </section>

              <section>
                <SectionHeading title="Pick up where you left off" href="/ask" linkLabel="All conversations" />
                {conversations.length === 0 ? <p className="text-sm text-muted">No conversations yet. Ask the Brain a question from the box above.</p> : (
                  <ul className="text-sm">
                    {conversations.slice(0, 5).map((c) => (
                      <li key={c.id} className="border-b border-line py-2.5 flex justify-between gap-3">
                        <Link href="/ask" className="truncate hover:underline">{c.title}</Link>
                        <span className="text-muted shrink-0">{new Date(c.created_at).toLocaleDateString()}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section>
                <SectionHeading title="Recent documents" href="/knowledge" linkLabel="All documents" />
                {docs.length === 0 ? <p className="text-sm text-muted">No documents uploaded yet. Upload company documents in Company Knowledge.</p> : (
                  <ul className="text-sm">
                    {docs.slice(0, 5).map((d) => <li key={d.id} className="border-b border-line py-2.5 flex justify-between"><span>{d.filename}</span><span className="text-muted">{`${d.chunks} section${d.chunks === 1 ? "" : "s"}`} · {new Date(d.created_at).toLocaleDateString()}</span></li>)}
                  </ul>
                )}
              </section>

              <section>
                <SectionHeading title="Active AI tasks" href="/tasks" linkLabel="All tasks" />
                {tasks.length === 0 ? <p className="text-sm text-muted">No tasks yet. Delegate one from the command box above.</p> : (
                  <div className="space-y-3">{tasks.slice(0, 3).map((t) => <TaskCard key={t.id} task={t} />)}</div>
                )}
              </section>
            </div>

            {/* Right rail — Moveworks pattern: proactively surface what
                needs attention, plus the first-steps checklist. */}
            <aside className="space-y-6">
              {doneCount < steps.length && (
                <section className="card p-5">
                  <h2 className="font-medium">Your first steps — {doneCount} of {steps.length} done</h2>
                  <p className="text-sm text-muted mt-1">Do these once and the Brain becomes useful for the whole company. Each step takes about a minute.</p>
                  <ul className="mt-4 space-y-3">
                    {steps.map((s) => (
                      <li key={s.label} className="text-sm">
                        <span className={s.done ? "text-muted line-through" : "font-medium"}>{s.done ? "✓ " : "○ "}{s.label}</span>
                        <span className="block text-muted text-xs mt-0.5">{s.why}</span>
                        {!s.done && <Link href={s.href} className="inline-block mt-1.5 bg-ink text-white text-xs px-3 py-1.5 rounded-full">{s.action}</Link>}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {alerts.length > 0 && (
                <section className="card p-5">
                  <SectionHeading title={`Needs attention (${alerts.length})`} href="/notifications" linkLabel="All notifications" />
                  <ul className="space-y-2">
                    {alerts.slice(0, 3).map((a) => (
                      <li key={a.id} className="text-sm flex justify-between gap-3">
                        <span>{a.message}</span>
                        <span className="text-muted shrink-0">{new Date(a.created_at).toLocaleDateString()}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {approvals.length > 0 && (
                <section>
                  <SectionHeading title="Tasks awaiting approval" href="/approvals" linkLabel="All approvals" />
                  <div className="space-y-3">{approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}</div>
                </section>
              )}

              {alerts.length === 0 && approvals.length === 0 && (
                <section className="card p-5">
                  <h2 className="font-medium">All clear</h2>
                  <p className="text-sm text-muted mt-1">Nothing needs your attention right now — no alerts, no approvals waiting.</p>
                </section>
              )}
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

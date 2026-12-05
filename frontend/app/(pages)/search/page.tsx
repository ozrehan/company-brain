"use client";
import { useState } from "react";
import Link from "next/link";
import { api, getWorkspaceId, type DocumentItem, type MemoryFactItem, type TaskItem } from "@/lib/api";
import { EmptyState, PageHeader } from "@/components/ui";

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [facts, setFacts] = useState<MemoryFactItem[] | null>(null);
  const [docs, setDocs] = useState<DocumentItem[] | null>(null);
  const [tasks, setTasks] = useState<TaskItem[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);

  async function search() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); return; }
    if (!q.trim()) return;
    setLoading(true); setError(null); setSearched(true);
    try {
      const [f, d, t] = await Promise.all([
        api<MemoryFactItem[]>(`/api/v1/workspaces/${ws}/memory/search?q=${encodeURIComponent(q)}`),
        api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`),
        api<TaskItem[]>(`/api/v1/workspaces/${ws}/tasks`),
      ]);
      setFacts(f);
      const needle = q.toLowerCase();
      setDocs(d.filter((x) => x.filename.toLowerCase().includes(needle)));
      setTasks(t.filter((x) => (x.title + " " + x.objective).toLowerCase().includes(needle)));
    } catch (e) { setError(e instanceof Error ? e.message : "Search failed"); }
    finally { setLoading(false); }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Knowledge" title="Search" intro="Search everything in your company space: remembered facts, documents and jobs. Results come only from your own company — never from anyone else's." />
      <div className="card p-4 flex gap-2 bg-surface">
        <input className="flex-1 bg-white !rounded-full !px-5" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search people, topics, documents, tasks…"
          aria-label="Search workspace" onKeyDown={(e) => { if (e.key === "Enter") search(); }} />
        <button onClick={search} disabled={loading || !q.trim()} className="btn-primary disabled:opacity-50">
          {loading ? "Searching…" : "Search"}
        </button>
      </div>
      {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
      {searched && !loading && !error && (
        <>
          {(facts?.length ?? 0) + (docs?.length ?? 0) + (tasks?.length ?? 0) === 0 ? (
            <EmptyState title="No results" body="Nothing in this workspace matches that search. Try a broader term, or upload documents that contain it." actionHref="/knowledge" actionLabel="Upload a document" />
          ) : (
            <>
              <section>
                <h2 className="font-medium mb-2">Memory facts ({facts?.length ?? 0})</h2>
                <ul className="space-y-2">{(facts ?? []).map((f) => (
                  <li key={f.id} className="border border-line rounded-lg p-3 bg-white text-sm">
                    <span className="text-xs text-muted">{f.kind} · confidence {f.confidence}</span>
                    <p className="mt-1">{f.content}</p>
                  </li>
                ))}</ul>
              </section>
              <section>
                <h2 className="font-medium mb-2">Documents ({docs?.length ?? 0})</h2>
                <ul className="space-y-2">{(docs ?? []).map((d) => (
                  <li key={d.id} className="border border-line rounded-lg p-3 bg-white text-sm flex justify-between gap-2">
                    <span>{d.filename}</span><span className="text-muted">{`${d.chunks} chunk${d.chunks === 1 ? "" : "s"}`}</span>
                  </li>
                ))}</ul>
                <Link href="/knowledge" className="text-sm underline mt-2 inline-block">Open Company Knowledge</Link>
              </section>
              <section>
                <h2 className="font-medium mb-2">Tasks ({tasks?.length ?? 0})</h2>
                <ul className="space-y-2">{(tasks ?? []).map((t) => (
                  <li key={t.id} className="border border-line rounded-lg p-3 bg-white text-sm">
                    <span className="font-medium">{t.title || t.objective}</span>
                    <span className="text-muted"> · {t.status}</span>
                  </li>
                ))}</ul>
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}

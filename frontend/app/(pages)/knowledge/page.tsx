"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, getToken, getWorkspaceId, type DocumentItem } from "@/lib/api";
import { HelpHint, statusWords } from "@/components/plain";
import { LoadingSkeleton, PageHeader, SectionHeading, Skeleton, StatCard } from "@/components/ui";

export default function KnowledgePage() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [selected, setSelected] = useState<DocumentItem | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const [testQ, setTestQ] = useState("");
  const [filter, setFilter] = useState("");
  const visibleDocs = docs.filter((d) => d.filename.toLowerCase().includes(filter.toLowerCase()));
  const [testResult, setTestResult] = useState<{ answer: string; citations: { document_name: string; score: number; vector?: number; tfidf?: number; fts?: number; graph_expanded?: boolean; text: string }[] } | null>(null);
  const [testing, setTesting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  async function testRetrieval() {
    const ws = getWorkspaceId();
    if (!ws || !testQ.trim()) return;
    setTesting(true);
    try { setTestResult(await api(`/api/v1/workspaces/${ws}/brain/ask`, { method: "POST", body: JSON.stringify({ question: testQ }) })); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setTesting(false); }
  }

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try { setDocs(await api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`)); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function onUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    const ws = getWorkspaceId();
    if (!file || !ws) return;
    setUploading(true); setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/api/v1/workspaces/${ws}/documents`, {
        method: "POST", headers: { Authorization: `Bearer ${getToken()}` }, body: form,
      });
      if (!res.ok) throw new Error((await res.json()).detail || "Upload failed");
      await load();
    } catch (err) { setError(err instanceof Error ? err.message : "Upload failed"); }
    finally { setUploading(false); if (fileRef.current) fileRef.current.value = ""; }
  }

  async function viewDoc(d: DocumentItem) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setSelected(d);
    const data = await api<{ chunks: { text: string }[] }>(`/api/v1/workspaces/${ws}/documents/${d.id}`);
    setDetail(data.chunks.map((c) => c.text).join("\n\n"));
  }

  async function removeDoc(d: DocumentItem) {
    const ws = getWorkspaceId();
    if (!ws) return;
    if (!confirm(`Delete ${d.filename}? This cannot be undone.`)) return;
    await api(`/api/v1/workspaces/${ws}/documents/${d.id}`, { method: "DELETE" });
    setSelected(null); setDetail(null); await load();
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Knowledge" title="Company Knowledge" intro="Every document the Brain can answer from. Upload a file and it becomes searchable — nothing here is shared outside your company space."
        actions={<><input ref={fileRef} type="file" accept=".txt,.md,.csv,.pdf,.docx,.xlsx" onChange={onUpload} className="hidden" />
        <button onClick={() => fileRef.current?.click()} disabled={uploading} className="btn-primary disabled:opacity-50">{uploading ? "Uploading…" : "Upload document"}</button></>} />
      {loading ? (
        // Stat-shaped skeletons, not zeroed stat cards: while the document
        // list is still loading the page must never flash "Documents 0 /
        // Searchable sections 0 / Flagged 0" — a zero is a claim, a
        // skeleton is honest. (Phase 10c nit 3; same rule as Tasks /
        // Analytics in v0.9.1.) The real StatCards only render once
        // loading is false, below.
        <>
          <div className="grid grid-cols-3 gap-3" role="status" aria-label="Loading">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
            <span className="sr-only">Loading…</span>
          </div>
          <LoadingSkeleton rows={3} />
        </>
      ) : (
        <>
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="Documents" value={`${docs.length}`} />
        <StatCard label="Searchable sections" value={`${docs.reduce((n, d) => n + d.chunks, 0)}`} />
        <StatCard label="Flagged for personal details" value={`${docs.filter((d) => d.pii_flagged).length}`} sub="Check before sharing" />
      </div>
      <HelpHint title="How documents work" href="/help#upload">
        <p>Upload a file (text, Word, Excel, CSV or PDF). The Brain reads it and splits it into searchable sections. When it says “Ready to search”, you can ask about it.</p>
      </HelpHint>
      {error && <p className="text-sm text-red-700">{error}</p>}
      {!loading && docs.length === 0 && !error && <p className="text-sm text-muted">No documents yet. Upload the first one above.</p>}
      {docs.length > 0 && (
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter documents by name…" aria-label="Filter documents" />
      )}
      {docs.length > 0 && visibleDocs.length === 0 && <p className="text-sm text-muted">No documents match “{filter}”.</p>}
      <div className="space-y-2">
        {visibleDocs.map((d) => (
          <div key={d.id} className="card p-4 flex justify-between items-center gap-3">
            <div className="min-w-0">
              <div className="font-medium text-sm truncate">{d.filename}</div>
              {/* Section count as one template string: JSX whitespace after
                  an expression collapsed in the rendered metadata, so the
                  page showed "1sections" / "2sections". The template
                  string guarantees the space, and the plural is correct
                  too. (Phase 10c nit 4.) */}
              <div className="text-xs text-muted mt-0.5">Added {new Date(d.created_at).toLocaleDateString()} · {`${d.chunks} section${d.chunks === 1 ? "" : "s"}`} · {(d.size_bytes / 1024).toFixed(1)} KB · {statusWords(d.status)}</div>
              {d.pii_flagged && <div className="text-xs mt-1"><span className="px-2 py-0.5 rounded-full bg-neutral-100">Contains personal details ({d.pii_types.join(", ")}) — check before sharing</span></div>}
            </div>
            <div className="flex gap-2 shrink-0">
              <button onClick={() => viewDoc(d)} className="btn-secondary !px-3 !py-1.5">View</button>
              <Link href={`/ask?q=${encodeURIComponent(`Summarize ${d.filename} and list its key points`)}`} className="btn-secondary !px-3 !py-1.5">Ask about this</Link>
              <button onClick={() => removeDoc(d)} className="btn-secondary !px-3 !py-1.5">Delete</button>
            </div>
          </div>
        ))}
      </div>
      {selected && detail !== null && (
        <div className="border border-line rounded-lg p-4 bg-white">
          <h2 className="font-medium mb-2">{selected.filename}</h2>
          <pre className="text-sm whitespace-pre-wrap text-neutral-700 max-h-96 overflow-auto">{detail}</pre>
        </div>
      )}
        </>
      )}
      <div className="card p-5 space-y-3">
        <SectionHeading title="Check how search works" />
        <p className="text-sm text-muted -mt-1">Ask a question here to see which passages the Brain would use to answer it — a quick way to check whether the right documents are uploaded.</p>
        <div className="flex gap-2">
          <input className="flex-1" value={testQ} onChange={(e) => setTestQ(e.target.value)} placeholder="Why did customer retention drop?" onKeyDown={(e) => { if (e.key === "Enter") testRetrieval(); }} />
          <button onClick={testRetrieval} disabled={testing} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">{testing ? "Searching…" : "Search"}</button>
        </div>
        {testResult && (
          <div className="space-y-2">
            <p className="text-sm">{testResult.answer}</p>
            {testResult.citations.map((cit, i) => (
              <div key={i} className="border border-line rounded p-3 text-sm">
                <div className="font-medium">{cit.document_name}{cit.graph_expanded ? " · found through a related topic" : ""}</div>
                <div className="text-xs text-muted">Match {Math.round(cit.score * 100)}% — how closely this passage matches your question</div>
                <details className="mt-1"><summary className="text-xs cursor-pointer">Technical detail (optional)</summary>
                  <p className="text-xs text-muted mt-1">Match scores from three search methods combined: meaning {cit.vector ?? "—"} · exact words {cit.fts ?? "—"} · key words {cit.tfidf ?? "—"}.</p>
                </details>
                <p className="text-neutral-700 mt-1">{cit.text}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

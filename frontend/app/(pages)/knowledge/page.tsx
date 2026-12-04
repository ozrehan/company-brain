"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, getToken, getWorkspaceId, type DocumentItem } from "@/lib/api";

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
    if (!ws) { setError("Select a workspace first (top bar)."); setLoading(false); return; }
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
      <h1 className="text-2xl font-semibold tracking-tight">Company Knowledge</h1>
      <p className="text-sm text-muted">Upload company documents (.txt, .md, .csv, .pdf, .docx, .xlsx). They are validated, chunked, indexed for hybrid search, and flagged if they contain personal data.</p>
      <div>
        <input ref={fileRef} type="file" accept=".txt,.md,.csv,.pdf,.docx,.xlsx" onChange={onUpload} className="hidden" />
        <button onClick={() => fileRef.current?.click()} disabled={uploading} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">{uploading ? "Uploading…" : "Upload document"}</button>
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {!loading && docs.length === 0 && !error && <p className="text-sm text-muted">No documents yet. Upload the first one above.</p>}
      {docs.length > 0 && (
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter documents by name…" aria-label="Filter documents" />
      )}
      {docs.length > 0 && visibleDocs.length === 0 && <p className="text-sm text-muted">No documents match “{filter}”.</p>}
      <div className="space-y-2">
        {visibleDocs.map((d) => (
          <div key={d.id} className="border border-line rounded-lg p-4 bg-white flex justify-between items-center gap-3">
            <div>
              <div className="font-medium text-sm">{d.filename}</div>
              <div className="text-xs text-muted">{d.chunks} chunks · {(d.size_bytes / 1024).toFixed(1)} KB · {d.status}{d.pii_flagged ? ` · PII flagged (${d.pii_types.join(", ")})` : ""}</div>
            </div>
            <div className="flex gap-2">
              <button onClick={() => viewDoc(d)} className="border border-line text-sm px-3 py-1.5 rounded-md">View</button>
              <Link href={`/ask?q=${encodeURIComponent(`Summarize ${d.filename} and list its key points`)}`} className="border border-line text-sm px-3 py-1.5 rounded-md">Ask about this</Link>
              <button onClick={() => removeDoc(d)} className="border border-line text-sm px-3 py-1.5 rounded-md">Delete</button>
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
      <div className="border border-line rounded-lg p-4 bg-white space-y-3">
        <h2 className="font-medium">Test hybrid retrieval</h2>
        <p className="text-sm text-muted">Ask a question and see the per-signal scores behind each citation — vector, full-text and TF-IDF fused by reciprocal-rank fusion. Graph-expanded citations are marked.</p>
        <div className="flex gap-2">
          <input className="flex-1" value={testQ} onChange={(e) => setTestQ(e.target.value)} placeholder="Why did customer retention drop?" onKeyDown={(e) => { if (e.key === "Enter") testRetrieval(); }} />
          <button onClick={testRetrieval} disabled={testing} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">{testing ? "Searching…" : "Search"}</button>
        </div>
        {testResult && (
          <div className="space-y-2">
            <p className="text-sm">{testResult.answer}</p>
            {testResult.citations.map((cit, i) => (
              <div key={i} className="border border-line rounded p-3 text-sm">
                <div className="font-medium">{cit.document_name}{cit.graph_expanded ? " · graph-expanded" : ""}</div>
                <div className="text-xs text-muted">fused {cit.score} · vector {cit.vector ?? "—"} · FTS {cit.fts ?? "—"} · TF-IDF {cit.tfidf ?? "—"}</div>
                <p className="text-neutral-700 mt-1">{cit.text}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api, getWorkspaceId, type AskResult, type ConversationDetail, type ConversationItem } from "@/lib/api";
import CitationList from "@/components/CitationList";
import { EmptyState, LoadingSkeleton } from "@/components/ui";

export default function AskPage() {
  return (
    <Suspense fallback={<LoadingSkeleton rows={3} />}>
      <AskPageInner />
    </Suspense>
  );
}

function AskPageInner() {
  const searchParams = useSearchParams();
  const [q, setQ] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeConv, setActiveConv] = useState<ConversationDetail | null>(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [conversationId, setConversationId] = useState<string | null>(null);

  async function loadHistory() {
    const ws = getWorkspaceId();
    if (!ws) { setHistoryLoading(false); return; }
    try { setConversations(await api<ConversationItem[]>(`/api/v1/workspaces/${ws}/brain/conversations`)); }
    catch { /* history is a bonus; the ask box still works without it */ }
    finally { setHistoryLoading(false); }
  }
  useEffect(() => { loadHistory(); }, []);
  // Prefill from a link such as Knowledge → "Ask about this" (?q=...).
  useEffect(() => {
    const preset = searchParams.get("q");
    if (preset) setQ(preset);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function openConversation(id: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setConversationId(id);
    setResult(null);
    try { setActiveConv(await api<ConversationDetail>(`/api/v1/workspaces/${ws}/brain/conversations/${id}`)); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed to load conversation"); }
  }

  function newConversation() {
    setConversationId(null); setActiveConv(null); setResult(null); setQ("");
  }

  async function ask() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Select a workspace first (top bar)."); return; }
    if (!q.trim()) return;
    setLoading(true); setError(null);
    try {
      const r = await api<AskResult>(`/api/v1/workspaces/${ws}/brain/ask`, {
        method: "POST", body: JSON.stringify({ question: q, conversation_id: conversationId }),
      });
      setResult(r);
      setConversationId(r.conversation_id);
      setActiveConv(null);
      await loadHistory();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Ask AI</h1>
          <p className="text-sm text-muted mt-1">Answers come from your company&apos;s uploaded documents, with citations. No document, no answer — the Brain never invents company facts.</p>
        </div>
        <button onClick={newConversation} className="border border-line text-sm px-3 py-1.5 rounded-md bg-white">New conversation</button>
      </div>

      <div className="flex gap-2">
        <input className="flex-1" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Ask about your company…" aria-label="Ask a question" onKeyDown={(e) => { if (e.key === "Enter") ask(); }} />
        <button onClick={ask} disabled={loading || !q.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Ask</button>
      </div>
      {loading && <LoadingSkeleton rows={2} />}
      {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
      {result && (
        <div className="space-y-4">
          <div className="border border-line rounded-lg p-4 bg-white">
            <div className="text-xs text-muted mb-2">Answered by {result.provider} / {result.model}</div>
            <p className="text-sm whitespace-pre-wrap">{result.answer}</p>
          </div>
          <div>
            <h2 className="font-medium mb-2">Sources</h2>
            <CitationList citations={result.citations} />
          </div>
        </div>
      )}

      {activeConv && (
        <div className="space-y-4">
          <h2 className="font-medium">{activeConv.title}</h2>
          {activeConv.messages.map((m, i) => (
            <div key={i} className={`border border-line rounded-lg p-4 ${m.role === "user" ? "bg-surface" : "bg-white"}`}>
              <div className="text-xs text-muted mb-2">{m.role === "user" ? "You" : "Company Brain"}</div>
              <p className="text-sm whitespace-pre-wrap">{m.content}</p>
              {m.citations && m.citations.length > 0 && (
                <div className="mt-3"><CitationList citations={m.citations} /></div>
              )}
            </div>
          ))}
          <p className="text-xs text-muted">Continue this conversation in the box above — your follow-up stays in this thread.</p>
        </div>
      )}

      <section>
        <h2 className="font-medium mb-3">Conversation history</h2>
        {historyLoading && <LoadingSkeleton rows={2} />}
        {!historyLoading && conversations.length === 0 && (
          <EmptyState title="No conversations yet" body="Ask your first question above. Every question and its cited answer is saved here so the team can revisit decisions." />
        )}
        <ul className="space-y-2">
          {conversations.map((c) => (
            <li key={c.id}>
              <button onClick={() => openConversation(c.id)} className={`w-full text-left border border-line rounded-lg p-3 bg-white text-sm hover:bg-surface ${conversationId === c.id ? "border-ink" : ""}`}>
                <span className="font-medium">{c.title}</span>
                <span className="text-muted"> · {new Date(c.created_at).toLocaleString()}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

"use client";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api, getWorkspaceId, type AskResult, type ConversationDetail, type ConversationItem } from "@/lib/api";
import CitationList from "@/components/CitationList";
import { EmptyState, LoadingSkeleton } from "@/components/ui";
import { HelpHint, Term } from "@/components/plain";

const EXAMPLE_QUESTIONS = [
  "What is our holiday leave policy?",
  "Why did customer retention drop last quarter?",
  "Who are our biggest customers?",
  "Summarise the latest sales pipeline",
];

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
  // Guard so a ?q= landing auto-submits exactly once (StrictMode mounts
  // effects twice in dev; without this the question would be asked twice).
  const autoAskedRef = useRef(false);

  async function loadHistory() {
    const ws = getWorkspaceId();
    if (!ws) { setHistoryLoading(false); return; }
    try { setConversations(await api<ConversationItem[]>(`/api/v1/workspaces/${ws}/brain/conversations`)); }
    catch { /* history is a bonus; the ask box still works without it */ }
    finally { setHistoryLoading(false); }
  }
  useEffect(() => { loadHistory(); }, []);
  // Prefill from a link such as Dashboard or Knowledge → "Ask about this"
  // (?q=...) — and submit it straight away. Before this fix the question
  // landed prefilled but unasked ("No conversations yet") and the user had
  // to click Ask a second time. (Phase 10c nit 2.) The question is passed
  // explicitly because setQ has not re-rendered yet at this point.
  useEffect(() => {
    const preset = searchParams.get("q");
    if (!preset || autoAskedRef.current) return;
    autoAskedRef.current = true;
    setQ(preset);
    void ask(preset);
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

  async function ask(question?: string) {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); return; }
    const text = (question ?? q).trim();
    if (!text) return;
    setLoading(true); setError(null);
    try {
      const r = await api<AskResult>(`/api/v1/workspaces/${ws}/brain/ask`, {
        method: "POST", body: JSON.stringify({ question: text, conversation_id: conversationId }),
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
          <p className="eyebrow mb-1">Work</p>
          <h1 className="text-2xl font-semibold tracking-tight">Ask AI</h1>
          <p className="text-sm text-muted mt-1">Ask about your company in plain English. Answers come only from your uploaded documents, and every answer shows the <Term term="Citation">source</Term> it came from — so you can check it. If no document covers your question, the Brain says so instead of guessing.</p>
        </div>
        <button onClick={newConversation} className="border border-line text-sm px-3 py-1.5 rounded-md bg-white">New conversation</button>
      </div>

      <div className="flex gap-2">
        <input className="flex-1 !rounded-full !px-5 !py-3" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Ask about your company…" aria-label="Ask a question" onKeyDown={(e) => { if (e.key === "Enter") ask(); }} />
        <button onClick={() => ask()} disabled={loading || !q.trim()} className="btn-primary disabled:opacity-50">Ask</button>
      </div>
      {loading && <LoadingSkeleton rows={2} />}
      {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
      {!result && !activeConv && conversations.length === 0 && (
        <div>
          <p className="text-sm text-muted mb-2">Not sure what to ask? Try one of these examples — click one to put it in the box, then edit it to fit your company:</p>
          <div className="flex flex-wrap gap-2">
            {EXAMPLE_QUESTIONS.map((ex) => (
              <button key={ex} onClick={() => setQ(ex)} className="border border-line bg-white text-sm px-3 py-1.5 rounded-full hover:bg-surface text-left">“{ex}”</button>
            ))}
          </div>
        </div>
      )}
      <HelpHint title="How asking works" href="/help#ask">
        <p>1. Type your question. 2. The Brain searches your documents. 3. You get an answer with numbered sources you can click to check.</p>
      </HelpHint>
      {result && (
        <div className="space-y-4">
          <div className="card p-5 bg-white">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3 mb-3">
              <span className="eyebrow">Answer · {result.citations.length} source{result.citations.length === 1 ? "" : "s"}</span>
              <span className="text-xs text-muted">{result.provider === "local" ? "Answered by the built-in Brain on this server — your documents never left the company." : `Answered by ${result.provider} (${result.model}).`}</span>
            </div>
            <p className="text-base leading-relaxed whitespace-pre-wrap">{result.answer}</p>
          </div>
          <div>
            <h2 className="font-medium mb-2">Sources — click a number to see the exact passage</h2>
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

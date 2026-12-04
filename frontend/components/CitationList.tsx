"use client";
import { useState } from "react";
import Link from "next/link";
import type { Citation } from "@/lib/api";

/** Moveworks-style citation cards: numbered, clickable, expandable with the
 *  per-signal scores behind each citation so an answer can be verified. */
export default function CitationList({ citations }: { citations: Citation[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!citations.length) return <p className="text-sm text-muted">No sources cited.</p>;
  return (
    <div className="space-y-2">
      {citations.map((c, i) => (
        <div key={c.chunk_id} className="border border-line rounded-md p-3 bg-surface">
          <button onClick={() => setOpen(open === i ? null : i)} className="w-full text-left" aria-expanded={open === i}>
            <span className="inline-flex items-center gap-2 text-sm">
              <span className="w-5 h-5 inline-flex items-center justify-center bg-ink text-white rounded-full text-[11px] font-medium">{i + 1}</span>
              <span className="font-medium">{c.document_name}</span>
              {c.graph_expanded && <span className="text-xs text-muted">· graph-expanded</span>}
              <span className="text-xs text-muted">· score {c.score.toFixed(2)}</span>
            </span>
          </button>
          <p className="text-sm text-neutral-700 mt-2">{c.text}</p>
          {open === i && (
            <div className="text-xs text-muted mt-2 border-t border-line pt-2">
              <p>How this source was ranked — vector {c.vector ?? "—"} · full-text {c.fts ?? "—"} · TF-IDF {c.tfidf ?? "—"} (fused by reciprocal-rank fusion).</p>
              <Link href="/knowledge" className="underline mt-1 inline-block">Open in Company Knowledge</Link>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

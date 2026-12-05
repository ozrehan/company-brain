"use client";
import { useState } from "react";
import Link from "next/link";
import type { Citation } from "@/lib/api";

/** Numbered source cards: each answer shows the exact passage it came from,
 *  so anyone can check it. The "why this passage" detail is in plain words. */
export default function CitationList({ citations }: { citations: Citation[] }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!citations.length) return <p className="text-sm text-muted">No sources were used for this answer.</p>;
  return (
    <div className="space-y-2">
      {citations.map((c, i) => (
        <div key={c.chunk_id} className="border border-line rounded-md p-3 bg-surface">
          <button onClick={() => setOpen(open === i ? null : i)} className="w-full text-left" aria-expanded={open === i}>
            <span className="inline-flex items-center gap-2 text-sm">
              <span className="w-5 h-5 inline-flex items-center justify-center bg-ink text-white rounded-full text-[11px] font-medium">{i + 1}</span>
              <span className="font-medium">{c.document_name}</span>
              {c.graph_expanded && <span className="text-xs text-muted">· found through a related topic</span>}
              <span className="text-xs text-muted">· match {Math.round(c.score * 100)}%</span>
            </span>
          </button>
          <p className="text-sm text-neutral-700 mt-2">{c.text}</p>
          {open === i && (
            <div className="text-xs text-muted mt-2 border-t border-line pt-2">
              <p>Why this passage? It matches the words and the meaning of your question. Match {Math.round(c.score * 100)}% means how closely it matches (100% would be a perfect match).</p>
              <Link href="/knowledge" className="underline mt-1 inline-block">Open in Company Knowledge</Link>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

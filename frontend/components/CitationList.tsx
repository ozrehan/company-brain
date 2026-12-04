import type { Citation } from "@/lib/api";

export default function CitationList({ citations }: { citations: Citation[] }) {
  if (!citations.length) return <p className="text-sm text-muted">No sources cited.</p>;
  return (
    <div className="space-y-2">
      {citations.map((c) => (
        <div key={c.chunk_id} className="border border-line rounded-md p-3 bg-surface">
          <div className="text-xs font-medium">{c.document_name} <span className="text-muted">· score {c.score}</span></div>
          <p className="text-sm text-neutral-700 mt-1">{c.text}</p>
        </div>
      ))}
    </div>
  );
}

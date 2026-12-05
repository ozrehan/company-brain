"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId } from "@/lib/api";
import { PageHeader, SectionHeading, StatCard } from "@/components/ui";

interface Fact { id: string; kind: string; content: string; source_type: string | null; source_name: string | null; confidence: number | null; created_at: string; }
interface Entity { id: string; name: string; type: string; confidence: number; }
interface Rel { subject: string; relation: string; object: string; }

export default function MemoryPage() {
  const [q, setQ] = useState("");
  const [facts, setFacts] = useState<Fact[]>([]);
  const [entities, setEntities] = useState<Entity[]>([]);
  const [rels, setRels] = useState<Rel[]>([]);
  const [conflicts, setConflicts] = useState<{ id: string; topic: string; detail: string; source_a: string; source_b: string; resolved: boolean }[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(query = "") {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [f, kg, cf] = await Promise.all([
        api<Fact[]>(`/api/v1/workspaces/${ws}/memory/search?q=${encodeURIComponent(query)}`),
        api<{ entities: Entity[]; relationships: Rel[] }>(`/api/v1/workspaces/${ws}/memory/entities`),
        api<{ id: string; topic: string; detail: string; source_a: string; source_b: string; resolved: boolean }[]>(`/api/v1/workspaces/${ws}/memory/conflicts`),
      ]);
      setFacts(f); setEntities(kg.entities); setRels(kg.relationships); setConflicts(cf);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Knowledge" title="Company Memory" intro="What the Brain remembers about your company. Every fact shows where it came from and when it was learned — and it is still here after a restart." />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="Facts remembered" value={`${facts.length}`} />
        <StatCard label="People, products & topics" value={`${entities.length}`} />
        <StatCard label="Connections" value={`${rels.length}`} />
        <StatCard label="Conflicts to check" value={`${conflicts.filter((c) => !c.resolved).length}`} sub={conflicts.length ? "Contradictory statements in different documents" : "None found"} />
      </div>
      <div className="flex gap-2">
        <input className="flex-1 !rounded-full !px-5" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search memory…" onKeyDown={(e) => { if (e.key === "Enter") load(q); }} />
        <button onClick={() => load(q)} className="btn-primary">Search</button>
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <section>
        <SectionHeading title="How things are connected" />
        {entities.length === 0 ? <p className="text-sm text-muted">No entities yet — upload documents and they are extracted automatically.</p> : (
          <>
            <svg viewBox="0 0 600 260" className="w-full border border-line rounded-lg bg-white" role="img" aria-label="Knowledge graph">
              {(() => {
                const pos = new Map<string, { x: number; y: number }>();
                entities.slice(0, 14).forEach((e, i) => {
                  const angle = (2 * Math.PI * i) / Math.max(entities.slice(0, 14).length, 1);
                  pos.set(e.name, { x: 300 + 240 * Math.cos(angle), y: 130 + 100 * Math.sin(angle) });
                });
                return (<>
                  {rels.filter((r) => pos.has(r.subject) && pos.has(r.object)).slice(0, 20).map((r, i) => {
                    const a = pos.get(r.subject)!; const b = pos.get(r.object)!;
                    return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#a3a3a3" strokeWidth="1" />;
                  })}
                  {[...pos.entries()].map(([name, p]) => (
                    <g key={name}>
                      <circle cx={p.x} cy={p.y} r="14" fill="#171717" />
                      <text x={p.x} y={p.y + 28} textAnchor="middle" fontSize="10" fill="#404040">{name.length > 18 ? name.slice(0, 18) + "…" : name}</text>
                    </g>
                  ))}
                </>);
              })()}
            </svg>
            <div className="flex flex-wrap gap-2 mt-2">{entities.map((e) => <span key={e.id} className="text-xs border border-line rounded-full px-2 py-1">{e.name} <span className="text-muted">({e.type})</span></span>)}</div>
            <ul className="text-sm mt-2 space-y-1">{rels.map((r, i) => <li key={i}>{r.subject} —{r.relation}→ {r.object}</li>)}</ul>
          </>
        )}
      </section>
      <section>
        <SectionHeading title="Memory conflicts" />
        {conflicts.length === 0 ? <p className="text-sm text-muted">No conflicts detected — contradictory statements in different documents will appear here, with both values kept.</p> : (
          <div className="space-y-2">
            {conflicts.map((cf) => (
              <div key={cf.id} className="border border-line rounded-lg p-3 bg-white text-sm">
                <span className="font-medium">{cf.topic}</span>{cf.resolved ? " · resolved" : " · unresolved"}
                <p className="text-neutral-700 mt-1">{cf.detail}</p>
                <p className="text-xs text-muted mt-1">{cf.source_a} vs {cf.source_b}</p>
              </div>
            ))}
          </div>
        )}
      </section>
      <section>
        <SectionHeading title="Memory facts" />
        {facts.length === 0 && !loading && <p className="text-sm text-muted">No facts match.</p>}
        <div className="space-y-2">
          {facts.map((f) => (
            <div key={f.id} className="border border-line rounded-lg p-3 bg-white text-sm">
              <span className="text-xs px-2 py-0.5 rounded-full bg-neutral-100 mr-2">{f.kind}</span>
              {f.content}
              <div className="text-xs text-muted mt-1">Source: {f.source_type || "—"}{f.source_name ? ` · ${f.source_name}` : ""}{f.confidence !== null ? ` · confidence ${f.confidence}` : ""} · {new Date(f.created_at).toLocaleString()}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

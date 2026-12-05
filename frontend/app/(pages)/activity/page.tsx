"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type AuditRow } from "@/lib/api";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader, StatCard } from "@/components/ui";

export default function ActivityPage() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      setRows(await api<AuditRow[]>(`/api/v1/workspaces/${ws}/admin/audit`));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load activity — the audit log is admin-only. Ask a workspace admin for access."); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Overview" title="Activity" intro="A permanent record of everything that happened in this company space. Nothing here can be edited or deleted. Latest 100 events, newest first." />
      <div className="grid grid-cols-2 gap-3">
        <StatCard label="Events shown" value={`${rows.length}`} sub="Latest 100, newest first" />
        <StatCard label="Can anyone edit this?" value="No" sub="The record is permanent" />
      </div>
      {loading && <LoadingSkeleton />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && (
        rows.length === 0 ? (
          <EmptyState title="No activity yet" body="Nothing has been recorded for this workspace. Upload a document or ask a question and the event will appear here." actionHref="/knowledge" actionLabel="Upload a document" />
        ) : (
          <div className="border border-line rounded-lg bg-white divide-y divide-neutral-100">
            {rows.map((r) => (
              <div key={r.id} className="p-4">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-medium text-sm">{r.event}</span>
                  <span className="text-xs text-muted">{new Date(r.created_at).toLocaleString()}</span>
                </div>
                {r.detail && Object.keys(r.detail).length > 0 && (
                  <p className="text-xs text-muted mt-1 break-words">{JSON.stringify(r.detail)}</p>
                )}
              </div>
            ))}
          </div>
        )
      )}
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type ApprovalItem } from "@/lib/api";
import ApprovalCard from "@/components/ApprovalCard";
import { PageHeader, SectionHeading, StatCard } from "@/components/ui";

interface AuditRow { id: string; event: string; user_id: string | null; detail: Record<string, unknown>; created_at: string; }

export default function SecurityPage() {
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [a, au] = await Promise.all([
        api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`),
        api<AuditRow[]>(`/api/v1/workspaces/${ws}/admin/audit`),
      ]);
      setApprovals(a); setAudit(au);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed — admin role required."); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Security & Governance" intro="Who approved what, and the permanent record of everything that happened. Only admins can see this page." />
      <div className="grid grid-cols-2 gap-3">
        <StatCard label="Pending approvals" value={`${approvals.length}`} />
        <StatCard label="Audit events" value={`${audit.length}`} sub="Latest 100 shown" />
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <section>
        <SectionHeading title="Pending approvals" />
        {approvals.length === 0 ? <p className="text-sm text-muted">No pending approvals.</p> :
          <div className="space-y-3">{approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}</div>}
      </section>
      <section>
        <SectionHeading title="Audit log (latest 100)" />
        {audit.length === 0 ? <p className="text-sm text-muted">No audit events yet.</p> : (
          <div className="border border-line rounded-lg overflow-auto bg-white">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left"><th className="px-3 py-2">Event</th><th className="px-3 py-2">User</th><th className="px-3 py-2">When</th></tr></thead>
              <tbody>
                {audit.map((r) => (
                  <tr key={r.id} className="border-b border-line"><td className="px-3 py-2">{r.event}</td><td className="px-3 py-2 text-muted">{r.user_id || "—"}</td><td className="px-3 py-2 text-muted">{new Date(r.created_at).toLocaleString()}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

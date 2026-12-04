"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type ApprovalItem } from "@/lib/api";
import ApprovalCard from "@/components/ApprovalCard";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader } from "@/components/ui";

export default function ApprovalsPage() {
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Select a workspace first (top bar)."); setLoading(false); return; }
    try {
      setApprovals(await api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load approvals — an admin role is required to view this queue."); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader title="Approvals" intro="Every high-risk action the Brain wants to take waits here for a human. Approving executes the safe subset and records a verified execution; rejecting executes nothing." />
      {loading && <LoadingSkeleton />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && (
        approvals.length === 0 ? (
          <EmptyState title="Nothing awaiting approval" body="No pending approvals. When an agent proposes a high-risk action — sending externally, publishing, or changing permissions — it will appear here first." actionHref="/tasks" actionLabel="View tasks" />
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-muted">{approvals.length} approval(s) pending.</p>
            {approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}
          </div>
        )
      )}
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type ApprovalItem } from "@/lib/api";
import ApprovalCard from "@/components/ApprovalCard";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader, StatCard } from "@/components/ui";
import { HelpHint } from "@/components/plain";

export default function ApprovalsPage() {
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      setApprovals(await api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load approvals — an admin role is required to view this queue."); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Overview" title="Approvals" intro="Before the Brain does anything risky — sending a message outside the company, publishing something, or changing who can do what — it waits here for a person to say yes or no." />
      <div className="grid grid-cols-2 gap-3">
        <StatCard label="Waiting for your decision" value={`${approvals.length}`} />
        <StatCard label="What happens if you reject" value="Nothing" sub="The task simply stops there" />
      </div>
      <HelpHint title="How approvals work" href="/help#approve"><p>Read what the Brain wants to do. Approve and it runs (the result is saved so you can check it). Reject and nothing happens at all.</p></HelpHint>
      {loading && <LoadingSkeleton />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && (
        approvals.length === 0 ? (
          <EmptyState title="Nothing awaiting approval" body="No pending approvals. When an agent proposes a high-risk action — sending externally, publishing, or changing permissions — it will appear here first." actionHref="/tasks" actionLabel="View tasks" />
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-muted">{approvals.length} item(s) waiting for your decision.</p>
            {approvals.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={load} />)}
          </div>
        )
      )}
    </div>
  );
}

"use client";
import { useState } from "react";
import { api, getWorkspaceId, type ApprovalItem } from "@/lib/api";

export default function ApprovalCard({ approval, onDecided }: { approval: ApprovalItem; onDecided: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function decide(decision: "approve" | "reject") {
    const ws = getWorkspaceId();
    if (!ws) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/api/v1/workspaces/${ws}/admin/approvals/${approval.id}`, {
        method: "POST", body: JSON.stringify({ decision }),
      });
      onDecided();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  }
  return (
    <div className="border border-line rounded-lg p-4 bg-white">
      <div className="flex justify-between items-start">
        <div>
          <div className="font-medium">{approval.action}</div>
          <div className="text-xs text-muted mt-1">Requested {new Date(approval.created_at).toLocaleString()}</div>
        </div>
        <span className="text-xs px-2 py-1 rounded-full bg-neutral-200 text-neutral-800">{approval.status}</span>
      </div>
      <pre className="text-xs bg-surface border border-line rounded p-2 mt-3 overflow-auto">{JSON.stringify(approval.payload, null, 2)}</pre>
      {error && <p className="text-sm text-red-700 mt-2">{error}</p>}
      <div className="flex gap-2 mt-3">
        <button disabled={busy} onClick={() => decide("approve")} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Approve</button>
        <button disabled={busy} onClick={() => decide("reject")} className="border border-line text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Reject</button>
      </div>
    </div>
  );
}

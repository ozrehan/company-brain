"use client";
import { useState } from "react";
import { api, getWorkspaceId, type ApprovalItem } from "@/lib/api";
import { humanize, statusWords, titleCase } from "@/components/plain";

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
          <div className="font-medium">{titleCase(approval.action)}</div>
          <div className="text-xs text-muted mt-1">Asked for {new Date(approval.created_at).toLocaleString()}{approval.task_id ? " · part of a job you gave the Brain" : ""}</div>
        </div>
        <span className="text-xs px-2 py-1 rounded-full bg-neutral-200 text-neutral-800">{statusWords(approval.status)}</span>
      </div>
      <p className="text-sm mt-3">If you approve: the action runs and what happened is saved under Tasks → “What was actually done”. If you reject: nothing happens at all.</p>
      <div className="text-sm bg-surface border border-line rounded p-3 mt-3 space-y-1">
        {Object.entries(approval.payload || {}).map(([k, v]) => (
          <div key={k} className="flex gap-2"><span className="text-muted shrink-0">{titleCase(k)}:</span><span className="break-words">{typeof v === "string" ? v : JSON.stringify(v)}</span></div>
        ))}
        {Object.keys(approval.payload || {}).length === 0 && <p className="text-muted">No extra details were given for this action.</p>}
      </div>
      <details className="mt-2"><summary className="text-xs cursor-pointer text-muted">See the full technical details</summary>
        <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{JSON.stringify(approval.payload, null, 2)}</pre>
      </details>
      {error && <p className="text-sm text-red-700 mt-2">{error}</p>}
      <div className="flex gap-2 mt-3">
        <button disabled={busy} onClick={() => decide("approve")} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Approve — let it run</button>
        <button disabled={busy} onClick={() => decide("reject")} className="border border-line text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Reject — do nothing</button>
      </div>
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api, getWorkspaceId, type AlertItem } from "@/lib/api";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader, StatCard, StatusBadge } from "@/components/ui";

export default function NotificationsPage() {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [filter, setFilter] = useState<"open" | "all">("open");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      setAlerts(await api<AlertItem[]>(`/api/v1/workspaces/${ws}/autonomy/alerts`));
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load notifications"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function acknowledge(id: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setBusyId(id);
    try {
      await api(`/api/v1/workspaces/${ws}/autonomy/alerts/${id}/acknowledge`, { method: "POST" });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to acknowledge"); }
    finally { setBusyId(null); }
  }

  const shown = filter === "open" ? alerts.filter((a) => a.status === "open") : alerts;
  const openCount = alerts.filter((a) => a.status === "open").length;

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Overview" title="Notifications" intro="Warnings the Brain raises on its own — when customer numbers drop, a document changes, or a connected app stops working. Each warning is based on real data, never guessed." />
      <div className="grid grid-cols-2 gap-3">
        <StatCard label="Open right now" value={`${openCount}`} />
        <StatCard label="All alerts" value={`${alerts.length}`} />
      </div>
      {loading && <LoadingSkeleton />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && (
        <>
          <div className="flex gap-2" role="tablist" aria-label="Filter notifications">
            <button onClick={() => setFilter("open")} aria-pressed={filter === "open"} className={`text-sm px-3 py-1.5 rounded-md border border-line ${filter === "open" ? "bg-ink text-white" : "bg-white"}`}>Open ({openCount})</button>
            <button onClick={() => setFilter("all")} aria-pressed={filter === "all"} className={`text-sm px-3 py-1.5 rounded-md border border-line ${filter === "all" ? "bg-ink text-white" : "bg-white"}`}>All ({alerts.length})</button>
          </div>
          {shown.length === 0 ? (
            <EmptyState title="No notifications here" body={filter === "open" ? "No open alerts. Monitors run on schedule and create an alert when a threshold is crossed — nothing to act on right now." : "No alerts have been created yet for this workspace."} actionHref="/analytics" actionLabel="View monitors" />
          ) : (
            <div className="space-y-3">
              {shown.map((a) => (
                <div key={a.id} className="border border-line rounded-lg p-4 bg-white">
                  <div className="flex flex-wrap justify-between items-start gap-2">
                    <div>
                      <div className="font-medium text-sm">{a.message}</div>
                      <div className="text-xs text-muted mt-1">{a.kind} · {new Date(a.created_at).toLocaleString()}</div>
                    </div>
                    <StatusBadge status={a.status} />
                  </div>
                  {a.task_id && (
                    <Link href="/tasks" className="text-sm underline mt-2 inline-block">View related task</Link>
                  )}
                  {a.status === "open" && (
                    <div className="mt-3">
                      <button onClick={() => acknowledge(a.id)} disabled={busyId === a.id} className="border border-line text-sm px-3 py-1.5 rounded-md disabled:opacity-50">
                        {busyId === a.id ? "Acknowledging…" : "Acknowledge"}
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

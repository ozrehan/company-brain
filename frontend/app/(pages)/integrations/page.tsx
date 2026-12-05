"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type IntegrationItem, type SyncLogItem } from "@/lib/api";
import { PageHeader, StatCard, StatusBadge } from "@/components/ui";

const WORKING = new Set(["google_workspace", "microsoft365", "slack", "github"]);

export default function IntegrationsPage() {
  const [items, setItems] = useState<IntegrationItem[]>([]);
  const [logs, setLogs] = useState<Record<string, SyncLogItem[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try { setItems(await api<IntegrationItem[]>(`/api/v1/workspaces/${ws}/integrations`)); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function connect(provider: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setMessage(null); setBusy(provider);
    try {
      const res = await api<{ status: string; detail: string; authorization_url?: string }>(
        `/api/v1/workspaces/${ws}/integrations/${provider}/oauth/start`);
      if (res.authorization_url) {
        window.open(res.authorization_url, "_blank");
        setMessage(`${provider}: opened the provider's OAuth page — approve there to connect.`);
      } else setMessage(`${provider}: ${res.status}`);
      await load();
    } catch (e) { setMessage(`${provider}: ${e instanceof Error ? e.message : "not configured — store OAuth client credentials first (POST /integrations/connect)."}`); }
    finally { setBusy(null); }
  }

  async function sync(provider: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setBusy(provider);
    try {
      const res = await api<{ job_id?: string; fetched?: number; new?: number }>(
        `/api/v1/workspaces/${ws}/integrations/${provider}/sync`, { method: "POST" });
      setMessage(res.job_id
        ? `${provider}: sync queued as job ${res.job_id} — poll Jobs for progress.`
        : `${provider}: sync done — fetched ${res.fetched}, new ${res.new}.`);
      await load();
    } catch (e) { setMessage(`${provider} sync: ${e instanceof Error ? e.message : "not available"}`); }
    finally { setBusy(null); }
  }

  async function disconnect(provider: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    setBusy(provider);
    try {
      const res = await api<{ status: string; credentials_revoked: number }>(
        `/api/v1/workspaces/${ws}/integrations/${provider}/disconnect`, { method: "POST" });
      setMessage(`${provider}: ${res.status} — ${res.credentials_revoked} credential(s) revoked.`);
      await load();
    } catch (e) { setMessage(`${provider}: ${e instanceof Error ? e.message : "Failed"}`); }
    finally { setBusy(null); }
  }

  async function showLogs(provider: string) {
    const ws = getWorkspaceId();
    if (!ws) return;
    try {
      const rows = await api<SyncLogItem[]>(`/api/v1/workspaces/${ws}/integrations/${provider}/sync-logs`);
      setLogs((prev) => ({ ...prev, [provider]: rows }));
    } catch (e) { setMessage(`${provider} logs: ${e instanceof Error ? e.message : "Failed"}`); }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Integrations" intro="Links to the apps your company already uses. A link only shows as connected after a real sign-in succeeds. Without your company's sign-in details it honestly says “not set up” — never a fake sync." />
      <div className="grid grid-cols-3 gap-3">
        <StatCard label="Apps listed" value={`${items.length}`} />
        <StatCard label="Connected" value={`${items.filter((i) => i.has_token).length}`} sub="Real sign-in verified" />
        <StatCard label="Items synced in total" value={`${items.reduce((n, i) => n + i.items_synced, 0)}`} />
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {message && <p className="text-sm border border-line rounded-lg p-3 bg-surface">{message}</p>}
      <div className="grid md:grid-cols-2 gap-3">
        {items.map((it) => (
          <div key={it.provider} className="card p-4">
            <div className="flex justify-between items-start gap-2"><div className="flex items-center gap-2"><span className="w-8 h-8 shrink-0 inline-flex items-center justify-center bg-ink text-white rounded-full text-sm font-medium" aria-hidden="true">{it.name.charAt(0)}</span><span className="font-medium">{it.name}</span></div><StatusBadge status={it.status} /></div>
            <div className="text-xs text-muted mt-1">Scopes: {it.scopes.join(", ")}</div>
            <div className="text-xs text-muted mt-1">
              {it.last_sync_at ? `Last sync: ${new Date(it.last_sync_at).toLocaleString()} · ` : "Never synced · "}
              {it.items_synced} items synced{it.has_token ? " · token stored (encrypted)" : " · no token"}
            </div>
            {it.last_error && <div className="text-xs text-red-700 mt-1">Last error: {it.last_error}</div>}
            {!WORKING.has(it.provider) && <div className="text-xs text-muted mt-1">Planned only — see CONNECTOR_TEMPLATE.md to add it.</div>}
            <div className="flex gap-2 mt-3 flex-wrap">
              <button disabled={busy === it.provider} onClick={() => connect(it.provider)} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Connect</button>
              <button disabled={busy === it.provider} onClick={() => sync(it.provider)} className="border border-line text-sm px-3 py-1.5 rounded-md disabled:opacity-50">Sync now</button>
              <button onClick={() => showLogs(it.provider)} className="border border-line text-sm px-3 py-1.5 rounded-md">Sync logs</button>
              <button onClick={() => disconnect(it.provider)} className="border border-line text-sm px-3 py-1.5 rounded-md">Disconnect</button>
            </div>
            {logs[it.provider] && (
              <div className="text-xs mt-3 space-y-1">
                {logs[it.provider].length === 0 && <p className="text-muted">No sync runs yet.</p>}
                {logs[it.provider].map((l) => (
                  <p key={l.id}>{l.status} — fetched {l.items_synced}, new {l.items_new}{l.error ? ` — ${l.error}` : ""} {l.finished_at ? `(${new Date(l.finished_at).toLocaleString()})` : ""}</p>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

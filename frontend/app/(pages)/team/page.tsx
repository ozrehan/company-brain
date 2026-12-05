"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type MemberItem, type Workspace } from "@/lib/api";
import { EmptyState, ErrorBox, LoadingSkeleton, PageHeader, StatCard, StatusBadge } from "@/components/ui";

const ROLE_DESCRIPTIONS: Record<string, string> = {
  owner: "Full control, including workspace ownership.",
  admin: "Manage members, policy, vault and approvals.",
  member: "Ask, delegate tasks and upload documents.",
  viewer: "Read-only: view answers, tasks and decisions.",
};

export default function TeamPage() {
  const [members, setMembers] = useState<MemberItem[]>([]);
  const [myRole, setMyRole] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [inviteMsg, setInviteMsg] = useState<string | null>(null);
  const [inviting, setInviting] = useState(false);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [m, wss] = await Promise.all([
        api<MemberItem[]>(`/api/v1/workspaces/${ws}/members`),
        api<Workspace[]>("/api/v1/workspaces"),
      ]);
      setMembers(m);
      setMyRole(wss.find((w) => w.id === ws)?.role ?? null);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed to load team"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  async function invite() {
    const ws = getWorkspaceId();
    if (!ws || !email.trim()) return;
    setInviting(true); setInviteMsg(null);
    try {
      await api(`/api/v1/workspaces/${ws}/members`, { method: "POST", body: JSON.stringify({ email: email.trim(), role }) });
      setInviteMsg(`Added ${email.trim()} as ${role}. They must already have an account — new people register first, then get added here.`);
      setEmail("");
      await load();
    } catch (e) { setInviteMsg(e instanceof Error ? e.message : "Failed to add member"); }
    finally { setInviting(false); }
  }

  const canInvite = myRole === "owner" || myRole === "admin";

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Team & Roles" intro="Who can access this workspace and what they can do. Roles are enforced server-side on every request — a viewer can never approve, invite, or change policy." />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="People" value={`${members.length}`} />
        <StatCard label="Owners & admins" value={`${members.filter((m) => m.role === "owner" || m.role === "admin").length}`} />
        <StatCard label="Members" value={`${members.filter((m) => m.role === "member").length}`} />
        <StatCard label="Viewers" value={`${members.filter((m) => m.role === "viewer").length}`} />
      </div>
      {loading && <LoadingSkeleton />}
      {error && <ErrorBox message={error} onRetry={() => { setLoading(true); setError(null); load(); }} />}
      {!loading && !error && (
        <>
          {members.length === 0 ? (
            <EmptyState title="No team members found" body="This workspace should always have at least its owner. If you see this, re-check the selected workspace in the top bar." />
          ) : (
            <div className="border border-line rounded-lg bg-white divide-y divide-neutral-100">
              {members.map((m) => (
                <div key={m.user_id} className="p-4 flex flex-wrap justify-between items-center gap-2">
                  <div>
                    <div className="font-medium text-sm">{m.full_name}</div>
                    <div className="text-xs text-muted">{m.email} · joined {new Date(m.joined_at).toLocaleDateString()}</div>
                    <div className="text-xs text-muted mt-1">{ROLE_DESCRIPTIONS[m.role] || ""}</div>
                  </div>
                  <StatusBadge status={m.role} />
                </div>
              ))}
            </div>
          )}
          <div className="border border-line rounded-lg p-4 bg-white space-y-3">
            <h2 className="font-medium">Add a member</h2>
            {!canInvite ? (
              <p className="text-sm text-muted">Your role is {myRole || "unknown"} — only owners and admins can add members. Ask a workspace admin to add someone for you.</p>
            ) : (
              <>
                <p className="text-sm text-muted">The person must already have a Company Brain account (they register on the Onboarding page first). Adding them here grants them this workspace with the chosen role.</p>
                <div className="flex flex-wrap gap-2">
                  <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="colleague@company.com" type="email" aria-label="Member email" className="flex-1 min-w-[12rem]" />
                  <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
                    <option value="viewer">Viewer</option>
                    <option value="member">Member</option>
                    <option value="admin">Admin</option>
                  </select>
                  <button onClick={invite} disabled={inviting || !email.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">
                    {inviting ? "Adding…" : "Add member"}
                  </button>
                </div>
                {inviteMsg && <p className="text-sm">{inviteMsg}</p>}
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}

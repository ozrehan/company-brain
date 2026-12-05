"use client";
import { useEffect, useState } from "react";
import { api, clearWorkspaceId, getToken, getWorkspaceId, setToken, type Workspace } from "@/lib/api";
import { PageHeader, SectionHeading } from "@/components/ui";

interface Policy { auto_approve_low_risk: boolean; auto_approve_medium_risk: boolean; allow_draft_email: boolean; allow_external_send: boolean; max_agent_steps: number; }

export default function SettingsPage() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [policyMsg, setPolicyMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("member");
  const [inviteMsg, setInviteMsg] = useState<string | null>(null);
  const [profile, setProfile] = useState<{ industry: string; mission: string; products: string; departments: string; goals: string; policies: string }>({ industry: "", mission: "", products: "", departments: "", goals: "", policies: "" });
  const [profileMsg, setProfileMsg] = useState<string | null>(null);

  const splitList = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const joinList = (xs: string[]) => (xs || []).join(", ");

  async function load() {
    try {
      setWorkspaces(await api<Workspace[]>("/api/v1/workspaces"));
      const ws = getWorkspaceId();
      if (ws) {
        setPolicy(await api<Policy>(`/api/v1/workspaces/${ws}/admin/policy`));
        const p = await api<{ industry: string | null; mission: string | null; products: string[]; departments: string[]; goals: string[]; policies: string[] }>(`/api/v1/workspaces/${ws}/profile`);
        setProfile({ industry: p.industry || "", mission: p.mission || "", products: joinList(p.products), departments: joinList(p.departments), goals: joinList(p.goals), policies: joinList(p.policies) });
      }
    }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }

  async function savePolicy() {
    const ws = getWorkspaceId();
    if (!ws || !policy) return;
    try {
      setPolicy(await api<Policy>(`/api/v1/workspaces/${ws}/admin/policy`, { method: "PUT", body: JSON.stringify(policy) }));
      setPolicyMsg("Autonomy policy saved. High-risk decisions always require human approval, regardless of these settings.");
    } catch (e) { setPolicyMsg(e instanceof Error ? e.message : "Failed"); }
  }
  async function saveProfile() {
    const ws = getWorkspaceId();
    if (!ws) return;
    try {
      await api(`/api/v1/workspaces/${ws}/profile`, { method: "PUT", body: JSON.stringify({ industry: profile.industry || null, mission: profile.mission || null, products: splitList(profile.products), departments: splitList(profile.departments), goals: splitList(profile.goals), policies: splitList(profile.policies) }) });
      setProfileMsg("Company profile saved. Brain answers now use it as context (cited as Company Profile).");
    } catch (e) { setProfileMsg(e instanceof Error ? e.message : "Failed — profile editing needs an admin role."); }
  }

  useEffect(() => { load(); }, []);

  async function invite(wsId: string) {
    setInviteMsg(null);
    try {
      await api(`/api/v1/workspaces/${wsId}/members`, { method: "POST", body: JSON.stringify({ email: inviteEmail, role: inviteRole }) });
      setInviteMsg(`Invited ${inviteEmail} as ${inviteRole}. They must already have an account.`);
      setInviteEmail("");
    } catch (e) { setInviteMsg(e instanceof Error ? e.message : "Failed"); }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Settings" intro="Your company space, your colleagues, and the rules for what the Brain may do on its own." />
      <div className="grid md:grid-cols-3 gap-3">
        {[
          ["Viewer", "Can only read."],
          ["Member", "Can ask, upload and give jobs."],
          ["Admin", "Can also invite people, approve, and change these rules."],
        ].map(([r, d]) => (
          <div key={r} className="card p-4"><div className="font-medium text-sm">{r}</div><p className="text-sm text-muted mt-1">{d}</p></div>
        ))}
      </div>
      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {workspaces.map((w) => (
        <div key={w.id} className="border border-line rounded-lg p-4 bg-white space-y-3">
          <div className="font-medium">{w.name} <span className="text-muted font-normal">· your role: {w.role}</span></div>
          <div className="text-sm text-muted">{w.industry || "No industry set"} — {w.description || "No description"}</div>
          <div className="flex flex-wrap gap-2">
            <input value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="colleague@company.com" />
            <select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
              <option value="viewer">Viewer</option><option value="member">Member</option><option value="admin">Admin</option>
            </select>
            <button onClick={() => invite(w.id)} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Invite member</button>
          </div>
          {inviteMsg && <p className="text-sm">{inviteMsg}</p>}
        </div>
      ))}
      {policy && (
        <div className="border border-line rounded-lg p-4 bg-white space-y-3">
          <h2 className="font-medium">Company profile</h2>
          <p className="text-sm text-muted">What the company does, sells and aims for, in your own words. The Brain keeps a short summary of this and uses it when a question is about the company itself. Lists are comma-separated.</p>
          <input value={profile.industry} onChange={(e) => setProfile({ ...profile, industry: e.target.value })} placeholder="Industry (e.g. Software)" className="w-full" />
          <input value={profile.mission} onChange={(e) => setProfile({ ...profile, mission: e.target.value })} placeholder="Mission" className="w-full" />
          <input value={profile.products} onChange={(e) => setProfile({ ...profile, products: e.target.value })} placeholder="Products (comma-separated)" className="w-full" />
          <input value={profile.departments} onChange={(e) => setProfile({ ...profile, departments: e.target.value })} placeholder="Departments (comma-separated)" className="w-full" />
          <input value={profile.goals} onChange={(e) => setProfile({ ...profile, goals: e.target.value })} placeholder="Goals (comma-separated)" className="w-full" />
          <input value={profile.policies} onChange={(e) => setProfile({ ...profile, policies: e.target.value })} placeholder="Policies (comma-separated)" className="w-full" />
          <button onClick={saveProfile} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Save company profile</button>
          {profileMsg && <p className="text-sm">{profileMsg}</p>}
        </div>
      )}
      {policy && (
        <div className="border border-line rounded-lg p-4 bg-white space-y-3">
          <h2 className="font-medium">What the Brain may do without asking</h2>
          <p className="text-sm text-muted">The rules for when the Brain must wait for a person. Risky things — sending messages outside the company, publishing, changing permissions — always need a person&apos;s approval, and that cannot be switched off.</p>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={policy.auto_approve_low_risk} onChange={(e) => setPolicy({ ...policy, auto_approve_low_risk: e.target.checked })} /> Let the Brain go ahead with small, low-risk choices on its own</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={policy.auto_approve_medium_risk} onChange={(e) => setPolicy({ ...policy, auto_approve_medium_risk: e.target.checked })} /> Let the Brain go ahead with medium-risk choices on its own</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={policy.allow_draft_email} onChange={(e) => setPolicy({ ...policy, allow_draft_email: e.target.checked })} /> Let the Brain write email drafts (drafts only — it never sends them)</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={policy.allow_external_send} onChange={(e) => setPolicy({ ...policy, allow_external_send: e.target.checked })} /> Let the Brain send messages outside the company (each one still needs a person&apos;s approval first)</label>
          <div className="text-sm">Most steps the Brain may take for one job: <input type="number" min={1} max={50} value={policy.max_agent_steps} onChange={(e) => setPolicy({ ...policy, max_agent_steps: Number(e.target.value) })} className="w-20" /></div>
          <button onClick={savePolicy} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Save policy</button>
          {policyMsg && <p className="text-sm">{policyMsg}</p>}
        </div>
      )}
      <button onClick={() => { setToken(null); clearWorkspaceId(); window.location.href = "/onboarding"; }} className="border border-line text-sm px-4 py-2 rounded-md">Sign out</button>
    </div>
  );
}

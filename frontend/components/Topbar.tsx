"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, setToken, setWorkspaceId, type Workspace } from "@/lib/api";

export default function Topbar() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setWsId(getWorkspaceId());
    api<Workspace[]>("/api/v1/workspaces").then(setWorkspaces).catch((e) => setError(e.message));
  }, []);

  return (
    <header className="h-14 border-b border-line bg-white flex items-center justify-between px-6">
      <div className="text-sm text-muted">{error ? error : workspaces.length ? `${workspaces.length} workspace(s)` : "Sign in to load your workspace"}</div>
      <div className="flex items-center gap-3">
        <select
          value={wsId || ""}
          onChange={(e) => { setWorkspaceId(e.target.value); setWsId(e.target.value); window.location.reload(); }}
          className="text-sm"
          aria-label="Workspace"
        >
          <option value="" disabled>Select workspace</option>
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.role})</option>)}
        </select>
        <button
          className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface"
          onClick={() => { setToken(null); window.location.href = "/onboarding"; }}
        >Sign out</button>
      </div>
    </header>
  );
}

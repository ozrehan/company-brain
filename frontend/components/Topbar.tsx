"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api, getWorkspaceId, setToken, setWorkspaceId, type Workspace } from "@/lib/api";

export default function Topbar({ onMenuClick, onPaletteClick }: { onMenuClick: () => void; onPaletteClick: () => void }) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [me, setMe] = useState<{ full_name: string; email: string } | null>(null);

  useEffect(() => {
    setWsId(getWorkspaceId());
    api<Workspace[]>("/api/v1/workspaces").then(setWorkspaces).catch((e) => setError(e.message));
    api<{ full_name: string; email: string }>("/api/v1/auth/me").then(setMe).catch(() => setMe(null));
  }, []);

  return (
    <header className="h-14 border-b border-line bg-white flex items-center justify-between px-4 md:px-6 gap-3 sticky top-0 z-30">
      <div className="flex items-center gap-3 min-w-0">
        <button onClick={onMenuClick} className="md:hidden border border-line rounded-md px-2 py-1.5 text-sm" aria-label="Open navigation menu">
          Menu
        </button>
        <div className="text-sm text-muted truncate">{error ? error : workspaces.length ? `Company space: ${workspaces.find((w) => w.id === wsId)?.name || `${workspaces.length} spaces`}` : "Sign in to load your company space"}</div>
      </div>
      <div className="flex items-center gap-2 md:gap-3">
        <button onClick={onPaletteClick} className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface hidden sm:inline-block" aria-label="Open command palette (Ctrl K)">
          Search <span className="text-muted">· Ctrl K</span>
        </button>
        <Link href="/help" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface hidden sm:inline-block">Help</Link>
        {me && <span className="text-sm hidden lg:inline-block" title={me.email}>{me.full_name}</span>}
        <select
          value={wsId || ""}
          onChange={(e) => { setWorkspaceId(e.target.value); setWsId(e.target.value); window.location.reload(); }}
          className="text-sm max-w-[10rem] md:max-w-none"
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

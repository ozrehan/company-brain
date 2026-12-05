"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, clearWorkspaceId, getToken, getWorkspaceId, resolveWorkspaceId, setToken, setWorkspaceId, type Workspace } from "@/lib/api";

export default function Topbar({ onMenuClick, onPaletteClick }: { onMenuClick: () => void; onPaletteClick: () => void }) {
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [me, setMe] = useState<{ full_name: string; email: string } | null>(null);

  async function load() {
    setLoading(true); setError(null);
    if (!getToken()) { setWorkspaces([]); setWsId(null); setLoading(false); return; }
    try {
      const list = await api<Workspace[]>("/api/v1/workspaces");
      setWorkspaces(list);
      // Never leave the user staring at an empty dropdown when they DO have
      // spaces: if nothing is stored (new device, cleared storage) or the
      // stored space is gone, pick their first space and remember it.
      // Pages read the stored space when they first load, so reload once
      // here when we changed it — after the reload the stored id is valid
      // and this branch is skipped, so it cannot loop.
      const before = getWorkspaceId();
      const resolved = resolveWorkspaceId(list);
      if (resolved && before !== resolved) {
        window.location.reload();
        return;
      }
      setWsId(resolved);
      api<{ full_name: string; email: string }>("/api/v1/auth/me").then(setMe).catch(() => setMe(null));
    } catch (e) {
      const status = e instanceof Error && "status" in e ? (e as { status: number }).status : 0;
      if (status === 401) {
        // Signed-in session expired or was rejected: sign out cleanly
        // instead of showing a broken product.
        setToken(null); clearWorkspaceId();
        router.push("/onboarding");
        return;
      }
      setError(e instanceof Error ? e.message : "Could not load your company spaces.");
    } finally { setLoading(false); }
  }

  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);

  const signedIn = !!getToken();
  const current = workspaces.find((w) => w.id === wsId);

  return (
    <header className="h-14 border-b border-line bg-white flex items-center justify-between px-4 md:px-6 gap-3 sticky top-0 z-30">
      <div className="flex items-center gap-3 min-w-0">
        <button onClick={onMenuClick} className="md:hidden border border-line rounded-md px-2 py-1.5 text-sm" aria-label="Open navigation menu">
          Menu
        </button>
        <div className="text-sm text-muted truncate">
          {error ? (
            <span>{error} <button onClick={load} className="underline text-ink">Try again</button></span>
          ) : loading ? "Loading your company space…" : current ? `Company space: ${current.name}` : signedIn ? "No company space yet" : "Sign in to load your company space"}
        </div>
      </div>
      <div className="flex items-center gap-2 md:gap-3">
        <button onClick={onPaletteClick} className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface hidden sm:inline-block" aria-label="Open command palette (Ctrl K)">
          Search <span className="text-muted">· Ctrl K</span>
        </button>
        <Link href="/help" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface hidden sm:inline-block">Help</Link>
        {me && <span className="text-sm hidden lg:inline-block" title={me.email}>{me.full_name}</span>}
        {signedIn && workspaces.length > 0 && (
          <select
            value={wsId || ""}
            onChange={(e) => { setWorkspaceId(e.target.value); setWsId(e.target.value); window.location.reload(); }}
            className="text-sm max-w-[10rem] md:max-w-none"
            aria-label="Company space"
          >
            {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.role})</option>)}
          </select>
        )}
        {signedIn && !loading && workspaces.length === 0 && !error && (
          <Link href="/onboarding" className="text-sm bg-ink text-white rounded-md px-3 py-1.5">Create your company space</Link>
        )}
        {signedIn ? (
          <button
            className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface"
            onClick={() => { setToken(null); clearWorkspaceId(); window.location.href = "/onboarding"; }}
          >Sign out</button>
        ) : (
          <Link href="/onboarding" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface">Sign in</Link>
        )}
      </div>
    </header>
  );
}

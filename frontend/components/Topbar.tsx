"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { api, clearWorkspaceId, getToken, getWorkspaceId, resolveWorkspaceId, setToken, setWorkspaceId, type Workspace } from "@/lib/api";

export default function Topbar({ onMenuClick, onPaletteClick }: { onMenuClick: () => void; onPaletteClick: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // True only after a load actually ran while signed in. The "Create your
  // company space" button must wait for this — otherwise it flashes (and
  // misleads) before the list has even arrived.
  const [loaded, setLoaded] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [me, setMe] = useState<{ full_name: string; email: string } | null>(null);
  const loadingRef = useRef(false);
  const lastTokenRef = useRef<string | null>(null);

  const load = useCallback(async () => {
    if (loadingRef.current) return;
    loadingRef.current = true;
    setLoading(true); setError(null);
    const token = getToken();
    lastTokenRef.current = token;
    setSignedIn(!!token);
    if (!token) { setWorkspaces([]); setWsId(null); setLoaded(false); setMe(null); setLoading(false); loadingRef.current = false; return; }
    try {
      const list = await api<Workspace[]>("/api/v1/workspaces");
      setWorkspaces(list);
      // Never leave the user staring at an empty dropdown when they DO have
      // spaces: if nothing is stored (new device, cleared storage) or the
      // stored space is gone, pick their first space and remember it.
      // No full-page reload here: pages remount on navigation and read the
      // stored id, and this component re-renders with the new list at once.
      setWsId(resolveWorkspaceId(list));
      setLoaded(true);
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
    } finally { setLoading(false); loadingRef.current = false; }
  }, [router]);

  // Load once on mount — and re-load whenever the auth state changes.
  // The Topbar lives in the app layout, so it does NOT remount when the
  // user signs up / signs in and is sent to "/" by client-side navigation;
  // the old code only loaded on mount, which is exactly why it showed
  // "No company space yet" right after signup/sign-in until a reload.
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const onAuth = () => { load(); };
    const onStorage = (e: StorageEvent) => {
      if (e.key === "cb_token" || e.key === "cb_workspace") load();
    };
    window.addEventListener("cb-auth-changed", onAuth);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("cb-auth-changed", onAuth);
      window.removeEventListener("storage", onStorage);
    };
  }, [load]);
  // Safety net: if the token changed since the last load (e.g. a sign-in
  // that did not go through setToken), re-load on navigation too.
  useEffect(() => {
    if (getToken() !== lastTokenRef.current) load();
    /* eslint-disable-next-line react-hooks/exhaustive-deps */
  }, [pathname]);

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
          ) : loading ? "Loading your company space…" : current ? `Company space: ${current.name}${current.is_demo ? " (Demo)" : ""}` : signedIn ? (loaded ? "No company space yet" : "Loading your company space…") : "Sign in to load your company space"}
        </div>
      </div>
      <div className="flex items-center gap-2 md:gap-3">
        <button onClick={onPaletteClick} className="hidden sm:flex items-center gap-2 text-sm text-muted border border-line rounded-full bg-surface pl-3 pr-2 py-1.5 hover:bg-white w-44 lg:w-64 justify-between" aria-label="Search your company (Ctrl K)">
          <span className="truncate">Search your company…</span>
          <kbd>Ctrl K</kbd>
        </button>
        <Link href="/help" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface hidden sm:inline-block">Help</Link>
        {me && <span className="text-sm hidden lg:inline-block" title={me.email}>{me.full_name}</span>}
        {signedIn && workspaces.length > 0 && (
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <button className="text-sm border border-line rounded-full bg-white px-3 py-1.5 shadow-soft hover:shadow-lift max-w-[12rem] md:max-w-none truncate" aria-label="Company space">
                {current ? `${current.name} (${current.role})${current.is_demo ? " · Demo" : ""}` : "Company space"}
              </button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content align="end" sideOffset={6} className="z-50 min-w-[14rem] bg-white border border-line rounded-lg shadow-lift p-1">
                <DropdownMenu.Label className="px-2 py-1.5 font-mono text-[11px] uppercase tracking-[0.14em] text-muted">Company space</DropdownMenu.Label>
                {workspaces.map((w) => (
                  <DropdownMenu.Item key={w.id} onSelect={() => { setWorkspaceId(w.id); setWsId(w.id); window.location.reload(); }}
                    className="px-2 py-2 text-sm rounded-md cursor-pointer outline-none focus:bg-surface data-[highlighted]:bg-surface flex justify-between gap-3">
                    <span className="truncate">{w.name} ({w.role}){w.is_demo ? " · Demo" : ""}</span>
                    {w.id === wsId && <span aria-hidden="true">✓</span>}
                  </DropdownMenu.Item>
                ))}
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        )}
        {signedIn && loaded && workspaces.length === 0 && !error && (
          <Link href="/onboarding#create-space" className="text-sm bg-ink text-white rounded-md px-3 py-1.5">Create your company space</Link>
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

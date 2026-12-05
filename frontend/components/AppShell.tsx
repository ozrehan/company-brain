"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Sidebar from "@/components/Sidebar";
import Topbar from "@/components/Topbar";
import CommandPalette from "@/components/CommandPalette";
import { api, clearWorkspaceId, getToken, getWorkspaceId, setToken, type Workspace } from "@/lib/api";

// Pages anyone may open without signing in.
const PUBLIC_PATHS = ["/onboarding", "/help"];

const GO_KEYS: Record<string, string> = {
  d: "/", a: "/ask", t: "/tasks", n: "/notifications", s: "/search",
  k: "/knowledge", m: "/memory", p: "/approvals",
};

export default function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [checked, setChecked] = useState(false);
  // True when the selected company space is a no-login demo space, so the
  // banner below can say so. Read from the API (not localStorage) so it
  // is right after a reload or in another tab too.
  const [isDemo, setIsDemo] = useState(false);
  const awaitingG = useRef(false);

  useEffect(() => {
    async function checkDemo() {
      if (!getToken()) { setIsDemo(false); return; }
      try {
        const list = await api<Workspace[]>("/api/v1/workspaces");
        const id = getWorkspaceId();
        setIsDemo(!!list.find((w) => w.id === id)?.is_demo);
      } catch { setIsDemo(false); }
    }
    checkDemo();
    window.addEventListener("cb-auth-changed", checkDemo);
    return () => window.removeEventListener("cb-auth-changed", checkDemo);
  }, [pathname]);

  // Route guard: a product must never show a working-looking dashboard to
  // someone with no account or no company space. Send them to onboarding,
  // which now either continues into their existing space or creates one.
  // Runs on every navigation so a sign-out or a cleared browser store
  // cannot strand the user on a dead page.
  useEffect(() => {
    if (PUBLIC_PATHS.includes(pathname)) { setChecked(true); return; }
    if (!getToken()) { router.replace("/onboarding"); return; }
    if (!getWorkspaceId()) { router.replace("/onboarding"); return; }
    setChecked(true);
  }, [pathname, router]);

  useEffect(() => {
    try { setCollapsed(localStorage.getItem("cb_sidebar_collapsed") === "1"); } catch { /* ignore */ }
  }, []);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((c) => {
      try { localStorage.setItem("cb_sidebar_collapsed", c ? "0" : "1"); } catch { /* ignore */ }
      return !c;
    });
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
        return;
      }
      if (typing || paletteOpen || helpOpen) return;
      if (e.key === "?") { setHelpOpen(true); return; }
      if (awaitingG.current) {
        awaitingG.current = false;
        const dest = GO_KEYS[e.key.toLowerCase()];
        if (dest) router.push(dest);
        return;
      }
      if (e.key.toLowerCase() === "g") {
        awaitingG.current = true;
        window.setTimeout(() => { awaitingG.current = false; }, 1200);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paletteOpen, helpOpen, router]);

  const isPublic = PUBLIC_PATHS.includes(pathname);

  // Public pages (landing/onboarding, help) get a clean public layout:
  // no app sidebar, no workspace topbar. Before this fix the onboarding
  // page rendered the full app shell, so a signed-out visitor saw the
  // sidebar plus "Loading your company space…" at the top — a dead
  // product frame around a landing page. (Phase 10c nit 1.)
  if (isPublic) {
    return (
      <div className="min-h-screen flex flex-col">
        <header className="border-b border-line bg-white">
          <div className="max-w-6xl w-full mx-auto px-4 md:px-6 h-14 flex items-center justify-between">
            <a href="/onboarding" className="font-semibold tracking-tight text-lg">Company Brain</a>
            <div className="flex items-center gap-2">
              <a href="/help" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface">Help</a>
              <a href="/onboarding" className="text-sm border border-line rounded-md px-3 py-1.5 hover:bg-surface">Sign in</a>
            </div>
          </div>
        </header>
        <main className="p-4 md:p-6 max-w-6xl w-full mx-auto flex-1">
          {children}
        </main>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} collapsed={collapsed} onToggleCollapse={toggleCollapsed} />
      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar onMenuClick={() => setMenuOpen(true)} onPaletteClick={() => setPaletteOpen(true)} />
        {isDemo && !isPublic && (
          <div className="bg-ink text-white px-4 md:px-6 py-2 flex flex-wrap items-center gap-2 text-sm">
            <span><strong>You&apos;re in the demo.</strong> This is a sample company space — nothing here is saved to a real account, and the demo ends after 60 minutes.</span>
            <button
              className="underline font-medium"
              onClick={() => { setToken(null); clearWorkspaceId(); router.push("/onboarding"); }}
            >Create an account to save your work</button>
          </div>
        )}
        <main className="p-4 md:p-6 max-w-6xl w-full mx-auto">
          {checked || isPublic ? children : <p className="text-sm text-muted">Loading…</p>}
        </main>
      </div>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      {helpOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center px-4" role="dialog" aria-label="Keyboard shortcuts">
          <div className="absolute inset-0 bg-black/40" onClick={() => setHelpOpen(false)} aria-hidden="true" />
          <div className="relative bg-white border border-line rounded-lg shadow-lg p-6 w-full max-w-sm">
            <h2 className="font-semibold text-lg">Keyboard shortcuts</h2>
            <ul className="text-sm mt-3 space-y-2">
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">Ctrl/⌘ K</kbd> — Open command palette</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">Esc</kbd> — Close dialogs</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">g</kbd> then <kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">d</kbd> — Go to Dashboard</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">g</kbd> then <kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">a</kbd> — Go to Ask AI</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">g</kbd> then <kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">t</kbd> — Go to Tasks</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">g</kbd> then <kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">n</kbd> — Go to Notifications</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">g</kbd> then <kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">s</kbd> — Go to Search</li>
              <li><kbd className="border border-line rounded px-1.5 py-0.5 bg-surface">?</kbd> — This help</li>
            </ul>
            <button onClick={() => setHelpOpen(false)} className="mt-4 bg-ink text-white text-sm px-4 py-2 rounded-md">Close</button>
          </div>
        </div>
      )}
    </div>
  );
}

"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Sidebar from "@/components/Sidebar";
import Topbar from "@/components/Topbar";
import CommandPalette from "@/components/CommandPalette";

const GO_KEYS: Record<string, string> = {
  d: "/", a: "/ask", t: "/tasks", n: "/notifications", s: "/search",
  k: "/knowledge", m: "/memory", p: "/approvals",
};

export default function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const awaitingG = useRef(false);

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

  return (
    <div className="flex min-h-screen">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} collapsed={collapsed} onToggleCollapse={toggleCollapsed} />
      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar onMenuClick={() => setMenuOpen(true)} onPaletteClick={() => setPaletteOpen(true)} />
        <main className="p-4 md:p-6 max-w-5xl w-full mx-auto">{children}</main>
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

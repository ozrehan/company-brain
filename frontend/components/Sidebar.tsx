"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { api, getWorkspaceId, type AlertItem, type ApprovalItem } from "@/lib/api";

const GROUPS: { heading: string; items: { href: string; label: string; badge?: "approvals" | "alerts" }[] }[] = [
  { heading: "Overview", items: [
    { href: "/", label: "Dashboard" },
    { href: "/notifications", label: "Notifications", badge: "alerts" },
    { href: "/approvals", label: "Approvals", badge: "approvals" },
    { href: "/activity", label: "Activity" },
  ]},
  { heading: "Work", items: [
    { href: "/ask", label: "Ask AI" },
    { href: "/tasks", label: "Tasks & Execution" },
    { href: "/decisions", label: "Decisions" },
    { href: "/workflows", label: "Workflows" },
  ]},
  { heading: "Knowledge", items: [
    { href: "/search", label: "Search" },
    { href: "/knowledge", label: "Company Knowledge" },
    { href: "/memory", label: "Company Memory" },
    { href: "/agents", label: "AI Agents" },
  ]},
  { heading: "Admin", items: [
    { href: "/team", label: "Team & Roles" },
    { href: "/integrations", label: "Integrations" },
    { href: "/models", label: "Model Intelligence" },
    { href: "/training", label: "Data & Training Centre" },
    { href: "/analytics", label: "Analytics" },
    { href: "/usage", label: "Usage & Reliability" },
    { href: "/security", label: "Security & Governance" },
    { href: "/settings", label: "Settings" },
  ]},
];

export default function Sidebar({ open, onClose, collapsed, onToggleCollapse }: {
  open: boolean; onClose: () => void; collapsed: boolean; onToggleCollapse: () => void;
}) {
  const pathname = usePathname();
  const [approvalCount, setApprovalCount] = useState<number | null>(null);
  const [alertCount, setAlertCount] = useState<number | null>(null);

  useEffect(() => {
    const ws = getWorkspaceId();
    if (!ws) return;
    api<ApprovalItem[]>(`/api/v1/workspaces/${ws}/admin/approvals`)
      .then((a) => setApprovalCount(a.length)).catch(() => setApprovalCount(null));
    api<AlertItem[]>(`/api/v1/workspaces/${ws}/autonomy/alerts`)
      .then((a) => setAlertCount(a.filter((x) => x.status === "open").length))
      .catch(() => setAlertCount(null));
  }, [pathname]);

  const nav = (
    <>
      <div className="px-5 py-4 border-b border-line flex items-start justify-between gap-2">
        <div className={collapsed ? "hidden" : undefined}>
          <div className="font-semibold tracking-tight text-lg">Company Brain</div>
          <div className="text-xs text-muted">AI Operating System</div>
        </div>
        <button onClick={onToggleCollapse} className="hidden md:inline-block border border-line rounded px-2 py-1 text-xs text-muted hover:text-ink" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title="Collapse sidebar">
          {collapsed ? "»" : "«"}
        </button>
      </div>
      <nav className="flex-1 overflow-y-auto py-2" aria-label="Main navigation">
        {GROUPS.map((g) => (
          <div key={g.heading} className="mt-2 first:mt-0">
            {!collapsed && <div className="px-5 pt-2 pb-1 text-[11px] font-medium uppercase tracking-wider text-muted">{g.heading}</div>}
            {g.items.map((item) => {
              const active = pathname === item.href;
              const badge = item.badge === "approvals" ? approvalCount : item.badge === "alerts" ? alertCount : null;
              return (
                <Link key={item.href} href={item.href} onClick={onClose} title={item.label}
                  className={`flex items-center ${collapsed ? "justify-center px-2" : "justify-between px-5"} py-2 text-sm ${active ? "bg-surface font-medium text-ink border-r-2 border-ink" : "text-neutral-600 hover:bg-surface"}`}
                  aria-current={active ? "page" : undefined}>
                  {collapsed ? (
                    <span className="w-7 h-7 flex items-center justify-center border border-line rounded-md text-xs font-medium" aria-label={item.label}>{item.label.charAt(0)}</span>
                  ) : (
                    <>
                      <span>{item.label}</span>
                      {badge !== null && badge > 0 && (
                        <span className="text-[11px] font-medium bg-ink text-white rounded-full px-2 py-0.5" aria-label={`${badge} pending`}>{badge}</span>
                      )}
                    </>
                  )}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>
      <div className="px-5 py-3 border-t border-line text-xs text-muted">
        {!collapsed && (
          <>
            <Link href="/onboarding" onClick={onClose} className="hover:text-ink">Sign in / Onboarding</Link>
            <div className="mt-1">Phase 7 · v0.7.0</div>
          </>
        )}
      </div>
    </>
  );

  return (
    <>
      {/* Desktop sidebar */}
      <aside className={`${collapsed ? "w-14" : "w-60"} shrink-0 border-r border-line bg-white h-screen sticky top-0 hidden md:flex flex-col transition-all`}>
        {nav}
      </aside>
      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-label="Navigation menu">
          <div className="absolute inset-0 bg-black/40" onClick={onClose} aria-hidden="true" />
          <aside className="absolute left-0 top-0 bottom-0 w-72 max-w-[85vw] bg-white flex flex-col shadow-lg">
            {nav}
          </aside>
        </div>
      )}
    </>
  );
}

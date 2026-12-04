"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/", label: "Company Brain" },
  { href: "/ask", label: "Ask AI" },
  { href: "/tasks", label: "Tasks & Execution" },
  { href: "/decisions", label: "Decisions" },
  { href: "/memory", label: "Company Memory" },
  { href: "/agents", label: "AI Agents" },
  { href: "/knowledge", label: "Company Knowledge" },
  { href: "/training", label: "Data & Training Centre" },
  { href: "/integrations", label: "Integrations" },
  { href: "/models", label: "Model Intelligence" },
  { href: "/workflows", label: "Workflows" },
  { href: "/analytics", label: "Analytics" },
  { href: "/security", label: "Security & Governance" },
  { href: "/settings", label: "Settings" },
  { href: "/onboarding", label: "Onboarding" },
];

export default function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="w-60 shrink-0 border-r border-line bg-white h-screen sticky top-0 flex flex-col">
      <div className="px-5 py-4 border-b border-line">
        <div className="font-semibold tracking-tight text-lg">Company Brain</div>
        <div className="text-xs text-muted">AI Operating System</div>
      </div>
      <nav className="flex-1 overflow-y-auto py-2">
        {NAV.map((item) => (
          <Link key={item.href} href={item.href}
            className={`block px-5 py-2 text-sm ${pathname === item.href ? "bg-surface font-medium text-ink border-r-2 border-ink" : "text-neutral-600 hover:bg-surface"}`}>
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="px-5 py-3 border-t border-line text-xs text-muted">Phase 1 · v0.1.0</div>
    </aside>
  );
}

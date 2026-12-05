"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import * as Dialog from "@radix-ui/react-dialog";
import { api, getWorkspaceId, type ConversationItem, type DocumentItem } from "@/lib/api";

type Entry = { label: string; hint: string; href: string };

const PAGES: Entry[] = [
  { label: "Go to Dashboard", hint: "Home", href: "/" },
  { label: "Go to Ask AI", hint: "Chat with the Brain", href: "/ask" },
  { label: "Go to Search", hint: "Search workspace", href: "/search" },
  { label: "Go to Tasks & Execution", hint: "Work", href: "/tasks" },
  { label: "Go to Notifications", hint: "Alerts", href: "/notifications" },
  { label: "Go to Approvals", hint: "Admin", href: "/approvals" },
  { label: "Go to Activity", hint: "Audit log", href: "/activity" },
  { label: "Go to Team & Roles", hint: "Admin", href: "/team" },
  { label: "Go to Company Knowledge", hint: "Documents", href: "/knowledge" },
  { label: "Go to Company Memory", hint: "Facts & graph", href: "/memory" },
  { label: "Go to Decisions", hint: "Work", href: "/decisions" },
  { label: "Go to Workflows", hint: "Work", href: "/workflows" },
  { label: "Go to Agents", hint: "Knowledge", href: "/agents" },
  { label: "Go to Integrations", hint: "Admin", href: "/integrations" },
  { label: "Go to Model Intelligence", hint: "Admin", href: "/models" },
  { label: "Go to Training Centre", hint: "Admin", href: "/training" },
  { label: "Go to Analytics", hint: "Admin", href: "/analytics" },
  { label: "Go to Usage & Reliability", hint: "Admin", href: "/usage" },
  { label: "Go to Security & Governance", hint: "Admin", href: "/security" },
  { label: "Go to Settings", hint: "Admin", href: "/settings" },
  { label: "Ask a question", hint: "Action", href: "/ask" },
  { label: "Create a task", hint: "Action", href: "/tasks" },
  { label: "Upload a document", hint: "Action", href: "/knowledge" },
];

export default function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState(0);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQ(""); setSelected(0);
    inputRef.current?.focus();
    const ws = getWorkspaceId();
    if (!ws) return;
    api<ConversationItem[]>(`/api/v1/workspaces/${ws}/brain/conversations`).then(setConversations).catch(() => undefined);
    api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`).then(setDocs).catch(() => undefined);
  }, [open ]);

  const entries = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const dynamic: Entry[] = [
      ...conversations.slice(0, 5).map((c) => ({ label: `Conversation: ${c.title}`, hint: "Recent chat", href: "/ask" })),
      ...docs.slice(0, 5).map((d) => ({ label: `Document: ${d.filename}`, hint: "Knowledge", href: "/knowledge" })),
    ];
    const all = [...PAGES, ...dynamic];
    if (!needle) return all;
    return all.filter((e) => (e.label + " " + e.hint).toLowerCase().includes(needle));
  }, [q, conversations, docs]);

  useEffect(() => { setSelected(0); }, [q]);

  function go(e: Entry) {
    onClose();
    router.push(e.href);
  }

  return (
    <Dialog.Root open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content aria-label="Command palette" aria-describedby={undefined}
          className="fixed z-50 left-1/2 top-24 -translate-x-1/2 w-full max-w-lg bg-white border border-line rounded-lg shadow-lift overflow-hidden focus:outline-none">
          <Dialog.Title className="sr-only">Command palette</Dialog.Title>
          <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="Type a command or search…"
            aria-label="Command palette"
            className="w-full border-0 px-4 py-3 text-sm focus:ring-0"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setSelected((s) => Math.min(entries.length - 1, s + 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setSelected((s) => Math.max(0, s - 1)); }
              if (e.key === "Enter" && entries[selected]) go(entries[selected]);
            }} />
        <ul className="max-h-80 overflow-y-auto border-t border-line py-1" role="listbox" aria-label="Results">
          {entries.length === 0 && <li className="px-4 py-3 text-sm text-muted">No matching command, page or item.</li>}
          {entries.slice(0, 12).map((e, i) => (
            <li key={e.label + e.href}>
              <button onClick={() => go(e)} onMouseEnter={() => setSelected(i)}
                className={`w-full text-left px-4 py-2 text-sm flex justify-between gap-3 ${i === selected ? "bg-surface font-medium" : ""}`}>
                <span className="truncate">{e.label}</span>
                <span className="text-xs text-muted shrink-0">{e.hint}</span>
              </button>
            </li>
          ))}
        </ul>
          <div className="border-t border-line px-4 py-2 text-xs text-muted">↑↓ to navigate · Enter to open · Esc to close</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

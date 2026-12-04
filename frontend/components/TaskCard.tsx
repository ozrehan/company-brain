import Link from "next/link";
import type { TaskItem } from "@/lib/api";

const STATUS_STYLE: Record<string, string> = {
  completed: "bg-neutral-900 text-white",
  running: "bg-neutral-200 text-ink",
  failed: "bg-white text-neutral-900 border border-neutral-400",
  awaiting_approval: "bg-neutral-200 text-ink",
  pending: "bg-neutral-100 text-neutral-600",
  partially_completed: "bg-neutral-200 text-ink",
  blocked_by_permissions: "bg-white text-neutral-900 border border-neutral-400",
  needs_info: "bg-neutral-200 text-ink",
};

export default function TaskCard({ task }: { task: TaskItem }) {
  return (
    <div className="border border-line rounded-lg p-4 bg-white">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-medium">{task.title}</div>
          <p className="text-sm text-muted mt-1">{task.objective}</p>
        </div>
        <span className={`text-xs px-2 py-1 rounded-full ${STATUS_STYLE[task.status] || "bg-neutral-100"}`}>{task.status}</span>
      </div>
      <div className="text-xs text-muted mt-3">
        {task.steps.length} step(s) · {task.steps.filter((s) => s.status === "done").length} done · Created {new Date(task.created_at).toLocaleString()}
      </div>
      {task.needs_info_question && <p className="text-sm mt-3 text-neutral-900 bg-surface border border-line rounded p-2">Needs info: {task.needs_info_question}</p>}
      {task.blocked_reason && <p className="text-sm mt-3 text-neutral-900 bg-surface border border-neutral-400 rounded p-2">Blocked: {task.blocked_reason}</p>}
      {task.steps.length > 0 && (
        <ul className="text-xs text-muted mt-3 space-y-1 border-t border-line pt-3">
          {task.steps.map((s) => (
            <li key={s.id}>{s.agent_id} · {s.tool} · {s.status}{s.duration_ms != null ? ` · ${s.duration_ms}ms` : ""}{s.attempts > 1 ? ` · ${s.attempts} attempts` : ""}{s.error ? ` — ${s.error.slice(0, 120)}` : ""}</li>
          ))}
        </ul>
      )}
      {task.result && <p className="text-sm mt-3 whitespace-pre-wrap border-t border-line pt-3">{task.result}</p>}
      <Link href="/tasks" className="text-sm underline mt-3 inline-block">View in Tasks</Link>
    </div>
  );
}

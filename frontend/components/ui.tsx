"use client";
import Link from "next/link";

/** Shared professional UI primitives — black/white/neutral only, no emoji. */

export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-md bg-neutral-200 ${className}`} />;
}

export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export function EmptyState({ title, body, actionHref, actionLabel }: {
  title: string; body: string; actionHref?: string; actionLabel?: string;
}) {
  return (
    <div className="border border-dashed border-line rounded-lg p-6 bg-surface text-center">
      <p className="font-medium text-sm">{title}</p>
      <p className="text-sm text-muted mt-1 max-w-md mx-auto">{body}</p>
      {actionHref && actionLabel && (
        <Link href={actionHref} className="btn-primary inline-block mt-4">
          {actionLabel}
        </Link>
      )}
    </div>
  );
}

export function PageHeader({ title, intro, actions, eyebrow }: {
  title: string; intro?: string; actions?: React.ReactNode; eyebrow?: string;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        {eyebrow && <p className="eyebrow mb-1">{eyebrow}</p>}
        <h1 className="display text-3xl">{title}</h1>
        {intro && <p className="text-sm text-muted mt-1 max-w-2xl">{intro}</p>}
      </div>
      {actions}
    </div>
  );
}

/** Glean-style stat: one LARGE number, one plain label, one honest source
 *  line. Only ever fed real backend numbers — never invented. Phase 10:
 *  the number is PT Serif display type, like Glean's large-number rows. */
export function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="card p-5 reveal">
      <div className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted">{label}</div>
      <div className="display text-4xl mt-2">{value}</div>
      {sub && <div className="text-xs text-muted mt-2">{sub}</div>}
    </div>
  );
}

/** Section heading with a right-side link — the pattern every section on
 *  the Glean / Copilot home uses. */
export function SectionHeading({ title, href, linkLabel }: { title: string; href?: string; linkLabel?: string }) {
  return (
    <div className="flex items-baseline justify-between mb-3">
      <h2 className="font-medium">{title}</h2>
      {href && linkLabel && <Link href={href} className="text-sm underline">{linkLabel}</Link>}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone: Record<string, string> = {
    completed: "bg-ink text-white",
    done: "bg-ink text-white",
    approved: "bg-ink text-white",
    executed: "bg-ink text-white",
    verified: "bg-ink text-white",
    open: "bg-neutral-200 text-neutral-800",
    pending: "bg-neutral-200 text-neutral-800",
    running: "bg-neutral-200 text-neutral-800",
    queued: "bg-neutral-200 text-neutral-800",
    failed: "bg-white text-neutral-900 border border-neutral-400",
    rejected: "bg-white text-neutral-900 border border-neutral-400",
    dead_letter: "bg-white text-neutral-900 border border-neutral-400",
  };
  const cls = tone[status] || "bg-neutral-100 text-neutral-700";
  return <span className={`text-xs px-2 py-1 rounded-full ${cls}`}>{status}</span>;
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="border border-line rounded-lg p-4 bg-surface text-sm" role="alert">
      <p className="font-medium">Something went wrong</p>
      <p className="text-muted mt-1">{message}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-3 border border-line bg-white text-sm px-3 py-1.5 rounded-md">
          Try again
        </button>
      )}
    </div>
  );
}

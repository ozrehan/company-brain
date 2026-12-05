"use client";
import { useState } from "react";

/** Plain-language helpers (Phase 8): one-line explanations for the words an
 *  ordinary employee should never have to look up. No jargon is introduced
 *  by these components — they only translate what is already on screen. */

/** Turn "send_email" / "awaiting_approval" into "send email" / "awaiting approval". */
export function humanize(s: string): string {
  return s.replace(/_/g, " ").replace(/\s+/g, " ").trim();
}

export function titleCase(s: string): string {
  const h = humanize(s);
  return h.charAt(0).toUpperCase() + h.slice(1);
}

export const GLOSSARY: { term: string; plain: string }[] = [
  { term: "Workspace", plain: "Your company's private space in Company Brain. Everything in it — documents, questions, tasks — belongs to your company only, and other companies cannot see it." },
  { term: "Agent", plain: "A specialist helper inside the Brain. Each one knows one job well — for example Finance looks at money, HR looks at people and policies — and it only does work you can check afterwards." },
  { term: "Approval", plain: "A human yes-or-no check. Before the Brain does anything risky — like sending a message outside the company or changing who can do what — it waits here for a person to approve or reject it." },
  { term: "Citation", plain: "The exact passage from one of your documents that an answer came from, shown so you can check it yourself instead of taking the Brain's word for it." },
  { term: "Source", plain: "One of your company's documents that an answer was taken from." },
  { term: "Task", plain: "A piece of work you asked the Brain to do, such as 'find out why retention dropped and draft a plan'. The Brain breaks it into steps and shows you each step." },
  { term: "Workflow", plain: "A fixed set of steps that runs across several teams — for example a product launch — with one step per team and one finished result at the end." },
  { term: "Decision", plain: "A record of a choice the Brain made while doing a task: what the options were, what evidence it used, and how sure it was. You can see it and overrule it." },
  { term: "Memory", plain: "Facts the Brain has remembered about your company — from documents, questions and past work — kept with where each fact came from and when it was learned." },
  { term: "Model", plain: "The AI engine that writes an answer. The built-in one runs on this server and never sends your data anywhere; outside ones (such as Claude or Gemini) only run if your company has set them up." },
  { term: "Provider", plain: "The company that runs an AI model — for example Amazon, Anthropic or Google — or 'local', meaning it runs on this server." },
  { term: "Adapter", plain: "A small add-on the Brain learns from your own labelled examples, so it gets better at sorting things your company's way — for example telling a pricing question from a retention question." },
  { term: "Training", plain: "Teaching the Brain from examples you label, so it learns how your company sorts and answers things. It never changes the facts in your documents, and it only starts after a person approves it." },
  { term: "Integration", plain: "A link to another system your company already uses — Gmail, Slack, GitHub and so on — so the Brain can read from it. It only connects after a real sign-in, never on its own." },
  { term: "A/B test", plain: "Trying two versions of the Brain's training side by side on real questions, to see which one gets more right before you keep one." },
  { term: "Drift", plain: "A warning that your new examples look different from the ones the Brain was taught on — worth checking before you train again." },
  { term: "Evaluation", plain: "A test run that checks how often the Brain picks the right model and gives a right answer, scored on your own tasks — not on anyone else's marketing numbers." },
];

/** A word with a dotted underline. Click it (or hover) to see one plain sentence. */
export function Term({ term, children }: { term: string; children?: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const entry = GLOSSARY.find((g) => g.term.toLowerCase() === term.toLowerCase());
  const label = children ?? term;
  if (!entry) return <span>{label}</span>;
  return (
    <span className="relative inline">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        title={entry.plain}
        className="underline decoration-dotted underline-offset-2 cursor-help text-inherit"
      >
        {label}
      </button>
      {open && (
        <span className="absolute left-0 top-full z-20 mt-1 w-72 max-w-[80vw] rounded-md border border-line bg-white p-3 text-left text-xs font-normal normal-case leading-relaxed text-neutral-700 shadow-lg">
          <span className="font-medium text-ink">{entry.term}: </span>
          {entry.plain}
          <button type="button" onClick={() => setOpen(false)} className="ml-2 underline" aria-label="Close explanation">Close</button>
        </span>
      )}
    </span>
  );
}

/** Small "how this works" box used on pages where people get stuck. */
export function HelpHint({ title, children, href }: { title: string; children: React.ReactNode; href?: string }) {
  return (
    <div className="border border-line rounded-lg p-4 bg-surface text-sm">
      <p className="font-medium">{title}</p>
      <div className="text-muted mt-1 space-y-1">{children}</div>
      {href && (
        <a href={href} className="underline mt-2 inline-block">Read the step-by-step guide</a>
      )}
    </div>
  );
}

/** Plain words for task / job / approval statuses shown across the app. */
export const STATUS_WORDS: Record<string, string> = {
  pending: "Waiting to start",
  running: "In progress",
  queued: "Waiting to start",
  completed: "Done",
  done: "Done",
  failed: "Did not finish",
  awaiting_approval: "Waiting for approval",
  needs_info: "Needs your answer",
  blocked_by_permissions: "Blocked — needs permission",
  partially_completed: "Partly done",
  approved: "Approved",
  rejected: "Rejected",
  open: "Open",
  executed: "Done",
  verified: "Checked and correct",
  deployed: "Live",
  indexed: "Ready to search",
  awaiting_approval_lower: "Waiting for approval",
};

export function statusWords(status: string): string {
  return STATUS_WORDS[status] || titleCase(status);
}

/** Plain words for background-job kinds. Unknown kinds are humanized, never hidden. */
export const JOB_KIND_WORDS: Record<string, string> = {
  task_run: "Running a task",
  integration_sync: "Syncing a connected app",
  retention_check: "Checking customer retention",
  monitor_check: "Checking for warnings",
  eval_loop: "Testing the Brain",
  reindex: "Re-reading documents for search",
};

export function jobKindWords(kind: string): string {
  return JOB_KIND_WORDS[kind] || titleCase(kind);
}

"use client";
import Link from "next/link";
import { GLOSSARY, Term } from "@/components/plain";

const GUIDES: { id: string; title: string; what: string; steps: { text: string; href: string; link: string }[] }[] = [
  {
    id: "ask", title: "Ask a question", what: "Get an answer from your company's own documents — with the exact passage it came from, so you can check it.",
    steps: [
      { text: "Go to Ask AI and type your question in plain words, for example “What is our holiday leave policy?”", href: "/ask", link: "Open Ask AI" },
      { text: "Press Ask. The Brain searches only your company's documents.", href: "/ask", link: "Open Ask AI" },
      { text: "Read the answer, then click a numbered source to see the passage it came from.", href: "/ask", link: "Open Ask AI" },
      { text: "If the answer says it could not find anything, that means no uploaded document covers it — upload the document first.", href: "/knowledge", link: "Upload a document" },
      { text: "Your question and answer are saved under Conversation history, so anyone on the team can revisit them.", href: "/ask", link: "See past questions" },
    ],
  },
  {
    id: "upload", title: "Upload a document", what: "Add a company file so the Brain — and your colleagues — can find and use what is in it.",
    steps: [
      { text: "Go to Company Knowledge and click Upload document.", href: "/knowledge", link: "Open Company Knowledge" },
      { text: "Pick a file: text, Word, Excel, CSV or PDF. It is checked, read, and split into searchable sections.", href: "/knowledge", link: "Open Company Knowledge" },
      { text: "When it says “Ready to search”, you can ask about it straight away.", href: "/ask", link: "Ask about it" },
      { text: "If a file is flagged as containing personal details (names, emails, ID numbers), check it before sharing it further.", href: "/knowledge", link: "See flagged files" },
    ],
  },
  {
    id: "delegate", title: "Give the Brain a job", what: "Ask the Brain to do a piece of work — research, a draft, a check — and follow its progress step by step.",
    steps: [
      { text: "Go to Tasks and describe the job in one sentence, for example “Find out why retention dropped and draft a plan to fix it”.", href: "/tasks", link: "Open Tasks" },
      { text: "Click Create task. The Brain breaks the job into steps and does the safe ones itself.", href: "/tasks", link: "Open Tasks" },
      { text: "Watch the status: “In progress”, “Waiting for approval”, “Needs your answer”, or “Done”.", href: "/tasks", link: "Open Tasks" },
      { text: "If it says “Needs your answer”, click the task and answer the question it asks — it cannot continue without you.", href: "/tasks", link: "Open Tasks" },
      { text: "When it is done, the result and every step it took are shown on the task, so you can check the work.", href: "/tasks", link: "Open Tasks" },
    ],
  },
  {
    id: "approve", title: "Approve (or reject) something", what: "Say yes or no before the Brain does anything risky, such as sending a message outside the company.",
    steps: [
      { text: "Go to Approvals. Each item says what the Brain wants to do and which task asked for it.", href: "/approvals", link: "Open Approvals" },
      { text: "Read “What happens if you approve” and “If you reject” on the item.", href: "/approvals", link: "Open Approvals" },
      { text: "Click Approve to let it run, or Reject to stop it. Rejecting does nothing at all — the task simply stops there.", href: "/approvals", link: "Open Approvals" },
      { text: "Approved actions are recorded under Tasks → What was actually done, with proof it happened.", href: "/tasks", link: "See completed work" },
    ],
  },
  {
    id: "decision", title: "Find a past decision", what: "See why a choice was made, what the other options were, and who made the call.",
    steps: [
      { text: "Go to Decisions. Every choice the Brain made while doing a task is listed, newest first.", href: "/decisions", link: "Open Decisions" },
      { text: "Each one shows the options it considered, the evidence it used, and how sure it was.", href: "/decisions", link: "Open Decisions" },
      { text: "High-risk choices always wait for a person; low-risk ones only go ahead on their own if your company allows it (see Settings).", href: "/settings", link: "Check the rules" },
      { text: "You can also search everything — facts, documents and tasks — from Search.", href: "/search", link: "Open Search" },
    ],
  },
  {
    id: "train", title: "Teach the Brain (training)", what: "Help the Brain get better at sorting your company's questions — for example telling a pricing question from a retention question.",
    steps: [
      { text: "Go to Teach the Brain and read “What training does — and does not do” first.", href: "/training", link: "Open Teach the Brain" },
      { text: "Create a teaching set: give it a name and a few labelled examples, such as “Customers say the Pro price is too high — pricing”.", href: "/training", link: "Open Teach the Brain" },
      { text: "A colleague with the right role approves the teaching set. Nothing trains without that approval.", href: "/training", link: "Open Teach the Brain" },
      { text: "Start the teaching run. You will see a score: how many it got right before, and how many after.", href: "/training", link: "Open Teach the Brain" },
      { text: "Only when the score is good and someone approves it does the taught version go live — and it can be rolled back.", href: "/training", link: "Open Teach the Brain" },
    ],
  },
];

export default function HelpPage() {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Help &amp; how-tos</h1>
        <p className="text-sm text-muted mt-1 max-w-2xl">
          Company Brain is your company&apos;s shared memory and helper. Upload documents, ask questions in plain
          English, and give it jobs to do. Everything it answers comes from your own documents — it never invents
          company facts — and anything risky waits for a person to say yes first.
        </p>
      </div>

      <section className="space-y-4">
        <h2 className="font-medium text-lg">The six things most people do here</h2>
        {GUIDES.map((g) => (
          <div key={g.id} id={g.id} className="border border-line rounded-lg p-5 bg-white scroll-mt-20">
            <h3 className="font-medium">{g.title}</h3>
            <p className="text-sm text-muted mt-1">{g.what}</p>
            <ol className="list-decimal pl-5 mt-3 space-y-2 text-sm">
              {g.steps.map((s, i) => (
                <li key={i}>
                  {s.text}{" "}
                  <Link href={s.href} className="underline whitespace-nowrap">{s.link} →</Link>
                </li>
              ))}
            </ol>
          </div>
        ))}
      </section>

      <section className="space-y-3">
        <h2 className="font-medium text-lg">Words you will see around the app</h2>
        <p className="text-sm text-muted">
          Click any underlined word anywhere in the app to see the same one-sentence explanation.
        </p>
        <dl className="space-y-2">
          {GLOSSARY.map((g) => (
            <div key={g.term} className="border border-line rounded-lg p-3 bg-white text-sm">
              <dt className="font-medium"><Term term={g.term} /></dt>
              <dd className="text-muted mt-1">{g.plain}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="border border-line rounded-lg p-5 bg-surface text-sm space-y-2">
        <h2 className="font-medium">Still stuck?</h2>
        <p className="text-muted">
          Check the Dashboard&apos;s “Your first steps” checklist — it shows exactly what your company has not done
          yet, with a link to do each step. If a page shows an error, try it again; if it keeps failing, tell your
          workspace admin what you were doing and what the message said.
        </p>
        <Link href="/" className="underline inline-block">Back to the Dashboard</Link>
      </section>
    </div>
  );
}

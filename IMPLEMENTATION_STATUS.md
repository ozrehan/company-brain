# Implementation Status — Phase 10c release (QA nits: public layout, auto-ask, loading skeletons, copy)

Verified on this VM (Python 3.12.3, Node 24, no Docker/Postgres binaries):
**pytest: 172 passed. Frontend `npm run build`: succeeds, 23 routes.**

## Phase 10c — real-browser QA nits (2026-12-06, v0.10.1)

A real-browser visual QA of v0.10.0 found 4 small nits plus a trust-strip
mystery. No redesign — fixes only, all frontend except the version bump.
1. Onboarding showed the app sidebar + Topbar "Loading your company
   space…" — AppShell rendered the full app shell on public pages.
   Fix: AppShell now returns a clean public layout (brand header + Sign
   in / Help only, no sidebar, no workspace topbar) for /onboarding and
   /help.
2. Dashboard Ask navigated to /ask?q=… prefilled but unsubmitted ("No
   conversations yet"). Fix: /ask auto-submits a ?q= value on landing
   (ask() takes an explicit question, since setQ has not re-rendered
   yet; a ref guard makes it fire exactly once).
3. Knowledge stat cards flashed "0" while loading. Fix: while loading
   the page now renders stat-shaped skeletons (3 grey cards + list
   skeleton); real StatCards only render once loading is false — same
   rule as Tasks/Analytics in v0.9.1.
4. Document metadata rendered "1sections". Cause: JSX whitespace after
   the {d.chunks} expression collapsed. Fix: section count is now one
   template string (`1 section` / `2 sections`) in Knowledge, Dashboard
   recent documents, and Search (`1 chunk` / `2 chunks`).
5. Trust strip: it DID exist in code (onboarding, "Built for companies,
   not just demos", only true claims) but sat third on the page as a
   quiet card, so QA reported no trust strip. Fix: moved directly under
   the hero as a horizontal strip with checkmarks, id="trust-strip",
   aria-label "What Company Brain guarantees". No compliance badges we
   do not hold — Glean's ISO/SOC 2/HIPAA badges are Glean's, not ours,
   and were never claimed.
Version bumped 0.10.0 → 0.10.1 (backend /health + sidebar footer) so the
live deploy is unambiguous.

## Phase 10b — Glean-source redesign + open-source reliability (2026-12-06, v0.10.0)

Rehan sent the REAL Glean homepage source (~/workspace/user/files/
pasted-text-1aba115f.txt, 786 KB, Webflow, published 2026-12-05). Design
tokens were extracted from it and verified in the file: primary blue
#343CED (17 uses) / #535BFF, lime accent #D8FD49, near-black #1F1F1F,
warm grey #e1dfd7; PT Serif display + DM Mono labels; H1 "Complete
context that makes AI work at enterprise scale."; large-number stat rows
(40+ LLMs, 110 hrs saved/user/year, 93% adoption, 275+ connectors,
3+ billion searches, 99.9% uptime); announcement banner; trust strip
(ISO 42001, HIPAA, TX-RAMP, SOC 2 Type II, ISO 27001, GDPR); pill
buttons with a soft shadow deepening on hover; fade/scale/stagger motion
with a failsafe + prefers-reduced-motion support.

Applied to Company Brain (design LANGUAGE only):
- Colours/fonts in tailwind.config.js + globals.css: brand #343CED,
  brandLight #535BFF, lime #D8FD49, ink #1F1F1F, warm line #e1dfd7;
  PT Serif display + DM Mono labels via open Google Fonts (system
  fallbacks if the font CDN is unreachable). The blue accent replaces
  the earlier black/white-only rule for accents.
- Pill primary buttons in brand blue with the soft-shadow hover lift;
  StatCard numbers now large PT Serif display type; PageHeader titles
  serif; sidebar active item + badges in brand blue.
- Onboarding landing: announcement strip (only a TRUE claim — the demo
  needs no account), centred serif hero with a lime highlight, numbered
  how-it-works, new "Built for every team" industry/department cards in
  our own words (Support/Sales/HR/Finance/Engineering/Operations),
  trust strip with only true claims (unchanged). Dashboard hero is serif;
  Ask/Delegate tabs use the brand colour.
- Motion: .reveal fade+rise with stagger delays, disabled under
  prefers-reduced-motion.
Deliberately NOT copied: any Glean text (headlines, copy), logos,
customer names or stats, images, trademarks, or proprietary scripts
(Osano, Qualified, VWO, GTM/cheq tracking). No compliance badges we do
not hold. Every number on our pages still comes from the real backend.

Open-source projects combined (measured, with fallbacks):
- fastembed 0.9.1 (Qdrant, Apache-2.0) — CPU-only ONNX neural
  embeddings, BAAI/bge-small-en-v1.5, 384-d, ~65 MB model, no torch.
  Replaces the hashed TF-IDF backend as primary when its model is
  cached (or EMBEDDING_BACKEND=fastembed); EMBEDDING_BACKEND=hashed
  forces the fallback. Measured 2026-12-06 on the 5 demo docs (17
  chunks): top-1 chunk correct on all 3 test questions, same as hashed,
  but at 0.72-0.87 instead of 0.11-0.16 — i.e. signal far above noise.
  Two honest findings while integrating: (1) neural cosine has a high
  baseline (~0.45-0.55 for unrelated text), so the vector-search
  relevance floor is now backend-dependent — 0.60 for neural backends,
  0.05 for hashed — measured on the demo docs; (2) the model download
  (~5 min on this box's slow egress) is only attempted when cached or
  explicitly requested, so a fresh deploy never hangs a request — it
  silently uses hashed TF-IDF instead. Tests: tests/test_fastembed.py
  (3 new: backend-when-cached, deterministic+separated vectors,
  env-forced hashed fallback). On Render the model is NOT vendored in
  the repo, so the live backend will use hashed TF-IDF until someone
  sets EMBEDDING_BACKEND=fastembed (one slow first load) — stated
  honestly, not claimed otherwise.
- Radix UI primitives (MIT) — @radix-ui/react-dropdown-menu 2.1.16 and
  @radix-ui/react-dialog 1.1.14. Replaced the hand-rolled workspace
  <select> in the Topbar with an accessible Radix dropdown menu
  (keyboard navigation, focus management, checkmark on the current
  space) and the hand-rolled CommandPalette overlay with a Radix Dialog
  (focus trap, Escape handling, portal). No paid service, no GPU.
- Fonts: PT Serif + DM Mono + Inter via Google Fonts (OFL/Apache-2.0),
  with system fallbacks.

Known limits (unchanged): live sync needs Rehan's OAuth creds; cloud
models need keys; free Postgres expires 2027-01-03; uploads do not
survive redeploy; fastembed is not active on Render until its model is
downloaded there (see above).

## Phase 10 — Ask AI answer quality + loading/copy nits (2026-12-05, v0.9.1)

A real-browser check of the demo found the answer itself was the weakest
part: "Why did customer retention drop in Q3?" returned four generic
Company Profile facts and never stated the cause, while the memo holding
the answer showed "Match 5%" and the profile "Match 95%". Root causes
(all reproduced locally before fixing):
- `routers/brain.py` hard-prepended the company profile as a chunk with
  a made-up score of 0.95 and put it first, because the question shared
  one word ("retention") with a profile goal.
- `providers.py` `_extractive_answer` let chunk rank dominate: every
  sentence of the first chunk won, including profile facts with zero
  overlap with the question; causal sentences ("because…") scored nothing
  extra; sentences were split on newlines, breaking wrapped sentences,
  and chunk-boundary splits duplicated sentences.
- `retrieval.py` RRF scores top out at ~0.049 (3 × 1/61), which the UI
  showed as "Match 5%" for the best passage.
Fixes:
- Profile is context, not the answer: it is only added as a cited
  passage for a genuinely general company question ("What products do we
  sell?"), decided by question type, and scored at half the best
  retrieved score so it can never outrank a document passage.
- The extractive answerer now ranks sentences by relevance first
  (stemmed overlap), gives +3 to causal sentences on 'why' questions,
  +1/+2 to numbered / change-stating evidence ("rose from 2.1% to
  3.4%"), splits paragraphs before sentences (headers are their own
  paragraph and are never quoted), joins wrapped lines, skips fragments
  without terminal punctuation, and dedupes chunk-boundary duplicates.
  'Why' answers are ordered cause first, then the numbers. Answers are
  plain narrative sentences with [n] markers matching the citation list.
- RRF scores are normalised by the maximum achievable fused score, so
  the top passage shows ~100% and scores always agree with the ranking.
- Nits: dashboard "1 things recorded" is now pluralised correctly;
  "Trend: unknown" is hidden on dashboard + Analytics (source shown
  instead); Knowledge, Tasks and Analytics show loading skeletons
  instead of zeroed stats while data loads.
- Live demo answer to "Why did customer retention drop in Q3?" is now:
  "Average first response time in Support increased from 4 hours to 11
  hours in Q3, because two support agents left and were not replaced.
  The main cause identified by the Support team is slow response times.
  New signups were 96 in Q3, up from 88 in Q2, so the drop is a
  retention problem, not an acquisition problem. Monthly churn rose from
  2.1% in Q2 to 3.4% in Q3." — with the memo cited at Match 100%.

## Phase 9 — no-login demo access (2026-12-05, v0.9.0)

"Explore the demo — no account needed" on /onboarding mints a fresh demo
user + its own seeded demo workspace (Acme Corp, 5 sample docs) via
`POST /api/v1/auth/demo` and drops straight into the dashboard — no email,
no password, no signup form. Real signup/sign-in are untouched.
- **Backend:** `app/demo.py` — fresh user + workspace per click (never a
  shared demo space), 60-minute JWT with a `demo` claim,
  `security.get_current_user` rejects any token whose demo claim does not
  match its user, demo user is `member` (invite / integrations / vault are
  admin-only and refused), demo accounts cannot password-sign-in and the
  demo email domain cannot be registered, 100 demo sessions/hour cap.
  `is_demo` flags on User/Workspace (+ `007_demo_postgres.sql`); the live
  Postgres gets the columns at startup via `_ensure_demo_columns()` since
  no migration step runs on deploy. Sample docs are bundled in
  `backend/app/demo_docs/` so the backend stays self-contained.
- **Frontend:** demo button on onboarding with a "Creating your demo…"
  state, reuses the v0.8.2 Topbar auto-select via setToken/setWorkspaceId;
  Topbar shows "(Demo)" on the workspace; AppShell shows a "You're in the
  demo — create an account to save your work" banner (driven by the API,
  not localStorage) whose action signs out of the demo and goes to signup.
- **Known gap:** demo workspaces are not auto-deleted yet (see TODO in
  `app/demo.py`) — deleting a workspace needs cascading deletes across
  every tenant table and belongs in a worker/scheduler, not ad-hoc code.
  The free Postgres expires 2027-01-03 in any case.

## Phase 9b — visual redesign to match the leading comparables (2026-12-05, v0.9.0)

Rehan asked for the design to match the companies that provide similar
software, found by scanning them ourselves. Pages actually fetched and
studied on 2026-12-05 (text fetch of the real pages — no live browser
available to this agent): glean.com home, moveworks.com home,
notion.com/product/ai, microsoft.com/en-us/microsoft-365/copilot, plus
search-based study of Linear's app shell (linear.app patterns via
teardowns). Gemini for Workspace page fetch failed (404 on the guessed
URL) — not claimed as scanned.

What was taken from each (layout/UX patterns only — no branding, logos,
names, marketing copy, or trademarked visuals copied):
- **Glean (glean.com):** white canvas, one saturated accent for action
  (ours: black), large light-weight centred hero headline, search-first
  home, numbered proof points (01/02/03), trust/compliance strip with
  only true claims, large-number stat rows, prompt→cited-answer example
  cards. Taken: landing hero + numbered "How it works" + trust strip on
  /onboarding, large-number StatCards on the dashboard.
- **Moveworks (moveworks.com):** conversation-first assistant, "search
  and act in one", proactively surfacing what needs attention. Taken:
  Ask/Delegate as one command bar, "Needs attention" right rail on the
  dashboard, answer card with a source-count header.
- **Notion (notion.com/product/ai):** clean minimal shell, collapsible
  sidebar, Recents, Cmd+K, governance/security section. Taken: sidebar
  groups + ⌘K hint, security claims strip, "pick up where you left off".
- **Microsoft 365 Copilot:** Home brings Chat + Cowork together, recent
  activity, suggested actions, pick up where you left off, grounded in
  your work. Taken: dashboard as a Home — greeting + command bar,
  recent conversations/documents, first-steps checklist in the rail.
- **Linear (app shell):** fixed left column, dim sidebar to emphasise
  content, 8pt grid, small radius, borders not shadows for hierarchy,
  keyboard-first (Cmd+K, g-chords, ? help). Taken: dimmer sidebar,
  6–8px radius scale, border-based cards, search pill in the topbar.
- Deliberately NOT copied: Glean's electric-blue branding and customer
  logos/stats, Moveworks' ServiceNow embedding, Notion's nested pages
  and paywall patterns, Copilot's Office integration and billing,
  Linear's dark default and indigo accent.

What changed (frontend only, no backend logic): design tokens in
`globals.css` + `tailwind.config.js` (pill primary buttons, card,
eyebrow, display type, 6–8–12px radius); `ui.tsx` gains StatCard +
SectionHeading and PageHeader gains an eyebrow; Sidebar dimmed with
⌘K hint and version v0.9.0; Topbar search is now a Glean-style pill
("Search your company… · Ctrl K"); AppShell demo banner is black/white
instead of amber and content widened to max-w-6xl; /onboarding is now a
real landing page (hero + numbered how-it-works + trust strip) with the
existing auth/demo logic untouched; dashboard is a Copilot-style Home
(2-column: pick-up-where-you-left-off + needs-attention rail); Ask
answers get a header (Answer · N sources · provider) and larger type.
All 22 routes kept, all data still from real backend APIs — no fake
numbers anywhere. Verified: pytest 165 passed, frontend build passes
(22 routes).

Phase 9b follow-up — "looks like a Word document" fix (same day): every
page was reworked so it scans in 5 seconds — PageHeader with eyebrow +
one-line plain-English summary + main action at the top, a real-number
StatCard strip, and content as cards / rows / chips / progress bars
instead of paragraphs. Training's 4-paragraph explainer became 4 cards;
Help guides became 2-column numbered step cards with one action each;
Knowledge, Tasks, Models, Memory, Team, Usage, Analytics, Integrations,
Security, Workflows, Decisions, Agents, Search, Notifications, Approvals
and Activity all got the same top treatment (stats + badges + section
headings). No page copy was invented — all numbers still come from the
backend. Re-verified after the rework: pytest 165 passed, frontend
build passes (22 routes).

## Phase 8b — signup + workspace selection fix (2026-12-05, v0.8.1) — URGENT

Verified on this VM (Python 3.12.3, Node 24, no Docker/Postgres binaries):
**pytest: 156 passed (154 Phase 8 baseline + 2 new first-run flow tests).
E2E acceptance: 60/60 steps passed (53 + 7 Phase 6). Router eval
(`scripts/eval_router.py`): 5/5 tasks, mean accuracy 1.00. Frontend
`npm run build`: succeeds (23 routes).** Live API flow re-verified by curl
against the public backend before shipping: register 201 → workspaces []
→ create 201 → list shows it → login again still lists it → upload 201 →
ask 200 with citations.

## Phase 8b — signup + workspace selection fix (2026-12-05, v0.8.1) — URGENT

Root cause (found by reproducing the live flow): the backend was NOT
broken — register/list/create/login/upload/ask all work via the API. The
bug was entirely in the frontend. The chosen workspace id lived ONLY in
`localStorage` (`cb_workspace`) and was set in exactly ONE place
(onboarding → "Create my company space"). Any path that skipped that one
click left the user stranded: the top bar showed a disabled "Select
workspace" with zero options, the home page showed an error, and all 47
`getWorkspaceId()` call sites across the app were dead. Specifically:
(1) after signing up, if the user navigated away before creating a space,
nothing ever brought them back to create one; (2) signing IN never loaded
or picked their existing spaces — the page still demanded a new space be
created; (3) the top bar never auto-selected a space the user already had,
even when `GET /workspaces` returned it; (4) no route guard existed, so
every page rendered dead instead of redirecting to onboarding.

Fix, all frontend (+ 2 backend tests locking the API contract):
- **Topbar:** loads spaces, auto-selects the user's first space when the
  stored one is missing/stale (one reload so pages read the right space —
  cannot loop: after reload the stored id is valid), shows a "Create your
  company space" button instead of a dead dropdown when there are none,
  retries on load failure, and on 401 signs out cleanly to onboarding.
  Sign-out now also clears the stored space (Topbar + Settings).
- **Onboarding:** after sign-in it fetches the account's spaces — existing
  spaces are listed with "Continue" buttons, and sign-in with a space goes
  straight to the dashboard. Sign-up takes an optional company name and
  finishes account + space in one click. Already-signed-in users see their
  spaces immediately instead of being asked to sign in again.
- **AppShell route guard:** any non-public page with no token or no space
  redirects to onboarding; public pages are `/onboarding` and `/help`.
- **Home:** the "no space" dead-end is now a card with a "Go to Onboarding"
  button. `lib/api.ts` gains `clearWorkspaceId()` and `resolveWorkspaceId()`.
- **Tests:** `tests/test_signup_workspace_flow.py` (2 tests) locks the
  first-run API contract; backend behaviour otherwise unchanged.

Honest limit: no live-browser drive was available to the fixing agent, so
the browser flow was verified by (a) curl against the public API for every
step of the flow, (b) confirming the shipped frontend bundle points at the
live backend URL (not localhost) and contains the new onboarding/topbar
strings, (c) `npm run build` passing, and (d) checking the live pages
return 200 after deploy. The parent agent should confirm the click-through
in a real browser with a fresh account.

Deploy lesson (2026-12-05): the first manual Render deploy was triggered
5 seconds after the last GitHub commit and went "live" while still serving
the OLD 0.8.0 code — re-triggering the same commit minutes later served
0.8.1 correctly. Never trigger a deploy within minutes of a gh.py push
finishing; wait, then verify `/health` shows the new version and re-trigger
if it does not.

## Phase 8 — understandable for ordinary employees (2026-12-05, v0.8.0)

Audit as a first-day employee found: sidebar labels with no explanation
("Model Intelligence", "Data & Training Centre", "Tasks & Execution");
jargon in visible copy (RAG, TF-IDF, pgvector, RRF, DLQ, adapter, macro-F1,
"hybrid retrieval", "orchestrator", "tool broker"); the getting-started
checklist buried below the KPIs; no example questions on Ask; document rows
showing "chunks · PII flagged"; approval cards dumping raw JSON payloads;
training scores as decimals (0.6667) and job types as code values
(`local_adapter`); router preview and router decisions dumped as raw JSON;
statuses shown as code words (`awaiting_approval`, `needs_info`).

What changed, all wired to the same real backend APIs, no fake data:
- **Plain language everywhere:** every page now opens with one plain-English
  line saying what it is for. Jargon is replaced, or explained in-line:
  "chunks" → "sections", "PII flagged" → "contains personal details — flagged
  so you can check it before sharing", "configured" → "ready to use / not set
  up yet", statuses → "Waiting for approval", "Needs your answer",
  "Blocked — needs permission", "Partly done". Technical scores stay only
  inside collapsed "Technical detail (optional)" sections.
- **Glossary + tooltips (`components/plain.tsx`):** 17 terms in one plain
  sentence each (workspace, agent, approval, citation, adapter, model,
  provider, training, drift, A/B test, evaluation, …). Clicking any
  underlined word anywhere shows its sentence; the same list is a section
  of the Help page.
- **First-run onboarding, centred on Home:** the "Your first steps" checklist
  (computed from real state — docs uploaded? first question asked? first job
  given? colleague added?) now sits at the top of the Dashboard for new
  workspaces, with a one-line "why" per step and a one-click button
  ("Upload a document", "Ask a question", …). It disappears once all five
  steps are done.
- **Help page (`/help`, 23rd route):** six how-tos, 3–5 plain steps each with
  links to the real page — ask a question, upload a document, give the Brain
  a job, approve/reject, find a past decision, teach the Brain — plus the
  full glossary. Linked from the sidebar, the top bar, Home, Ask, Knowledge,
  Tasks, Approvals and Training.
- **Ask:** four clickable example questions (clearly labelled as examples to
  edit, not answers); "Answered by" now says in plain words whether the
  built-in Brain on this server answered (data never left the company) or
  which outside AI did; sources headed "click a number to see the exact
  passage".
- **Knowledge:** document rows now read "Added 5 Dec 2026 · 12 sections ·
  48 KB · Ready to search"; "Test hybrid retrieval" → "Check how search
  works", with match shown as a percentage and the three search-method
  scores hidden behind "Technical detail (optional)".
- **Tasks / approvals:** background jobs → "Background work" with plain job
  names ("Running a task", "Syncing a connected app"); executions →
  "What was actually done"; approval cards now say what happens if you
  approve vs reject, show the request as readable label/value lines, and
  keep the raw JSON only inside "See the full technical details".
- **Training ("Teach the Brain"):** new plain intro — what training does
  (teaches sorting), what it does NOT do (never changes facts, never sends
  data elsewhere), and that approval is needed twice. Scores shown as
  percentages ("before teaching 50% right → after 67% right"); job types,
  A/B tests and drift warnings all in plain words; per-type scores behind
  "Score per type (optional detail)".
- **Models ("AI Models"):** provider cards show "Ready to use / Not set up
  yet", cost as "$ per 1,000 words", context as "can read about N words at
  once"; router preview now answers in a sentence ("For this job the Brain
  would use … because …"); router decisions listed as readable rows.
- **Navigation:** every sidebar item now carries a plain subtitle ("Ask AI —
  Ask about your company", "Teach the Brain — Train it on your examples",
  "Usage & Health — How much it is used", …); "Tasks & Execution" →
  "Tasks", "Model Intelligence" → "AI Models", "Data & Training Centre" →
  "Teach the Brain". Top bar shows the company space name instead of
  "N workspace(s)". Onboarding renamed "Get started" with the company space
  explained in one sentence. Settings explains roles (Viewer/Member/Admin)
  and the autonomy rules in plain words.
- **Still confusing, honestly:** the Models page is still the most technical
  page — it is labelled "Do I need to understand this page? No" for that
  reason. The Training page still asks for labelled examples in CSV form,
  which a non-technical employee may need a colleague's help with the first
  time. Error messages from the server (e.g. a failed upload) still show the
  server's wording, not a plain-language rewrite.

## Phase 7 — professional polish (2026-12-05, v0.7.0)

Audit found the backend already exposed alerts, conversations, audit log,
metrics and KPIs, but almost none of it had a UI; the sidebar was a flat
15-item list labelled "Phase 1 · v0.1.0"; there was no mobile navigation,
no loading skeletons, and no dedicated approvals / team / activity pages.
Phase 7 adds, all wired to real backend endpoints, no invented data:

- **New pages:** /notifications (monitor alerts + acknowledge), /approvals
  (pending-approval queue with approve/reject), /team (member list + invite,
  roles enforced server-side), /activity (admin audit log, latest 100),
  /usage (real metrics: task success rate, jobs, verified executions, router
  decisions by provider, eval runs; honest note that no billing is tracked
  and cloud providers only run with keys), /search (memory facts + documents
  + tasks, workspace-scoped).
- **New backend endpoint:** `GET /workspaces/{id}/members` (any member may
  view; non-members get 404, unauthenticated get 401) + 3 tests.
- **Ask AI:** conversation history list + open a past conversation with its
  messages and citations; follow-ups continue the same thread.
- **Dashboard:** real company KPIs from `/autonomy/analytics/kpis`
  (null values shown as "—" with the honest empty-state note), open-alerts
  section, loading skeletons.
- **Navigation:** grouped sidebar (Overview / Work / Knowledge / Admin),
  live pending-approval and open-alert badges, mobile drawer with menu
  button, sticky topbar, responsive padding. Shared `components/ui.tsx`
  (Skeleton, EmptyState, PageHeader, StatusBadge, ErrorBox) used across
  new and updated pages. Knowledge page gains a document name filter.
- **Design:** black/white/neutral only; the amber approval badge was
  replaced with a neutral badge. No emoji icons, no gradients, no fake
  metrics or testimonials anywhere.
- **Honestly unavailable (shown as real empty/unavailable states, not
  faked):** no billing/cost tracking (providers bill externally), no
  in-app email invites (invitees must already have an account), audit log
  is admin-only (non-admins see the honest access message), no SSO/MFA.

## Phase 7b — market-informed polish (2026-12-05, v0.7.0)

### Market scan (web search, product pages / docs / reviews, 2026-12-05)

- **Glean** (enterprise AI search): unified search-first home, personalised
  feed of relevant docs/topics, permission-aware cited answers, verified
  knowledge cards. Taken: search-first home command bar and a "for you"
  feed (recent docs/conversations/needs-attention, all real data).
  Not copied: electric-blue branding, 100+ app integrations, Go Links
  (no short-link backend exists), published ARR/marketing metrics.
- **Moveworks** (AI assistant on web): inline Citation Cards inside answers,
  persistent Threads, notifications panel, "search and act in one".
  Taken: numbered, expandable citation cards with per-signal scores and a
  link into Company Knowledge; conversations already existed as threads and
  are now presented that way. Not copied: ServiceNow embedding, 100-language
  support, proprietary MoveLM.
- **Notion / Notion AI**: Cmd/Ctrl+K search, collapsible sidebar, Home with
  Recents, Inbox fixed in the top corner, conversational onboarding with a
  checklist. Taken: Cmd+K command palette, collapsible sidebar (persisted),
  Recents on Home, a getting-started checklist computed from real workspace
  state. Not copied: nested infinite pages, dark-mode toggle, paid Agents
  upsell patterns (Notion's paywall-without-warning is a trust failure we
  deliberately avoid — every feature here is either working or labelled
  unavailable).
- **Linear**: keyboard-first, command palette, dense rows, Inbox triage,
  board/list views, status as the primary signal. Taken: Cmd+K palette,
  g-chords (g d/a/t/n/s), "?" shortcut help, Tasks List/Board toggle with
  status columns. Not copied: dark theme default, purple accent, coloured
  status dots (kept neutral badges per our design system), local-first sync
  engine (no backend for it).
- **Microsoft 365 Copilot**: Home brings Chat + Cowork together in one
  prompt box with a toggle; Tasks view for long-running work; skills used
  shown per response. Taken: home Ask/Delegate toggle in a single command
  bar; answers already show provider/model. Not copied: Code/Autopilot
  app-building, usage-based billing, Office file editing (no backend).
- **Google Gemini for Workspace**: side panel, inline citations, explicit
  source selection ("tell it exactly what to use"). Taken: inline numbered
  citations and per-document "Ask about this" (prefills Ask with a real
  question about that document). Not copied: NotebookLM-style curated
  source sets — our retrieval already scopes to the workspace, and a
  per-question document filter does not exist in the backend yet.
- **Asana / Monday / ClickUp**: boards with status columns, approvals
  inside the flow, portfolios/goals, templates. Taken: task board view and
  approvals already gated inside execution; workflow templates already
  existed. Not copied: colour-coded status columns, Gantt/timeline views,
  custom fields, time tracking (none have a backend here; adding them as
  decoration would be fake).
- **Coda AI** (now Superhuman Docs): AI inside docs/tables, AI columns,
  living summaries, templates. Taken: per-document AI action ("Ask about
  this"). Not copied: doc-as-app tables, AI columns across rows, MCP server
  (no backend for row-level AI or external MCP writes).

### What changed in 7b

- **Command palette (Ctrl/⌘K):** navigate to any page, run actions, jump
  to recent conversations/documents (live API data, keyboard navigable).
- **Collapsible sidebar** (Notion-style, persisted in localStorage) +
  **keyboard shortcuts** (g-chords, "?" help dialog) + **focus-visible
  rings** for accessibility.
- **Home:** Ask/Delegate toggle in one command bar (Copilot Home pattern),
  getting-started checklist from real state, Recents (documents +
  conversations), KPIs and needs-attention feed retained.
- **Tasks:** List/Board toggle (Linear/Asana pattern), status columns from
  real task statuses; empty columns say so honestly.
- **Citations:** numbered Moveworks-style cards, expandable per-signal
  scores (vector/FTS/TF-IDF), link into Company Knowledge.
- **Knowledge → Ask:** "Ask about this" prefills Ask AI via `?q=` (Ask
  page reads the query param through a Suspense boundary).
- **Topbar:** shows the signed-in user's name (from `/auth/me`).
- **TaskCard:** amber/red status fills replaced with neutral tones to
  match the black/white/neutral design system.
- Verification for 7b: `npm run build` passes (22 routes), e2e 60/60,
  pytest 154 passed (re-run after 7b).
Backend booted with uvicorn v0.6.0; `/health`, a cross-department retention
workflow over real HTTP (parent completed, 6/6 department child tasks
completed), KPIs (revenue 16240, pipeline 56500, retention 96.6%, churn
3.4%), 15/15 agents implemented, and the continuous eval loop (mean
accuracy 1.00) were verified, then the server was stopped and the port
confirmed closed.
One real bug was found by live testing and fixed during this phase: the
`data_analysis` agent's plan uses `list_documents`, but that tool was not
in its allowlist, so the orchestrator correctly blocked the step and the
retention workflow only partially completed. The read-only tool was added
to the agent, and the workflow assertions were tightened to require
`completed` (not `partially_completed`) so this class of bug is caught by
tests in future. Two further real bugs were found by tests and fixed: the
churn/retention regexes did not match the memo's wording ("rose from 2.1%
in Q2 to 3.4%"), and the pipeline total in the test was mis-added
(56500, not 47500).

## Status key
- **Fully** — implemented, tested, working here.
- **Partially** — real foundation + some working behaviour; remainder listed.
- **Not implemented** — planned, explicitly not built.
- **Requires credentials** — needs keys/accounts the user must supply.
- **Requires infra** — needs infrastructure not present on this VM.
- **Requires manual review** — needs a human/security review before prod.

## Deliverables (Section 18)

| # | Deliverable | Status | Notes |
|---|---|---|---|
| 1 | Complete application source code | Fully | backend + frontend, see tree below |
| 2 | Working frontend | Fully | Next.js 14, 16 routes, builds green |
| 3 | Working backend | Fully | FastAPI, boots, health/readiness green |
| 4 | Database schema and migrations | Fully | SQLAlchemy models + Postgres DDL 001 (pgvector, RLS comments) + 002 Phase 2 + 003 Phase 3 (jobs, execution_records, task needs_info/blocked_reason, step timeline/checkpoint columns) + 004 Phase 4 (integration_sync_logs, webhook_events) + **005 Phase 5 + 006 Phase 6 (monitors, alerts, eval_recommendations, tasks.workflow_template/parent_task_id)** + SQLite FTS5 |
| 5 | AI provider abstraction | Fully | ABC + local/OpenAI/Ollama/Bedrock/**Anthropic Claude/Gemini** (Phase 5, best-of-best, optional, `NotConfigured` without keys) |
| 6 | Model router | Fully | Task/complexity/sensitivity/cost/latency routing + fallback chain (exercised in tests, now deduped) + persisted decisions + 5-task eval harness (accuracy/latency/cost in DB, `best_available` recorded) + best-first order Ergo → Claude → Gemini → OpenAI → Ollama → local for hard tasks; sensitive data local-only |
| 7 | Company memory engine | Fully for Phase 2 scope | Hybrid retrieval (vector + FTS + TF-IDF, RRF), knowledge graph (nodes/edges/neighbours/evidence, graph expansion), temporal facts + supersede, conflict detection, conversation summaries, decision outcomes, workflow memory, company profile context. Full KG reasoning and neural embeddings are still open (see below). |
| 8 | Document ingestion pipeline | Fully | Validation, magic bytes, extraction (txt/md/csv/pdf/docx/xlsx), chunking, dedup, PII, lineage |
| 9 | Agent orchestration foundation | Fully | **15/15 agents implemented and routable** (Phase 6 adds Executive, Engineering, Procurement, Operations, Security with real handlers); LangGraph state machine (plan → execute → verify → escalate → finish), parallel steps, checkpoints + resume, conflict detection, distinct task states, DLQ, cross-department workflow templates (parent + child tasks, one verified outcome). |
| 10 | Secure tool execution architecture | Fully | Allowlisted broker, schema validation, policy gates, approval for high-risk, injection scan, Fernet vault, **approved-action execution with verification** (Phase 3: executor.py, one ExecutionRecord per approval, outbox/SMTP honesty, soft-delete only) |
| 11 | Authentication and authorisation | Partially | bcrypt + JWT + RBAC + tenant membership. SSO/MFA not implemented. |
| 12 | Multi-tenant data isolation | Fully | tenant_id on every row, server-side membership, cross-tenant tests (403/404). Postgres RLS is provided as SQL comments — **requires manual review** to enable. |
| 13 | Testing suite | Fully | **151 pytest tests** incl. tenant isolation, injection, persistence-across-restart, vector ranking, graph, router eval + fallback, conflicts, profile context, worker jobs, execution, agents, connector framework, Phase 5 items, + **Phase 6: 15/15 agents, 3 workflow templates, monitors (all 4 kinds), KPIs incl. empty state, policy flip, challenge, eval loop + recommendations, worker dispatch of monitor/eval/workflow jobs, autonomy tenant isolation** |
| 14 | Docker setup | Partially | docker-compose.yml + Dockerfiles provided, now with `redis` + `celery_worker` services. **Requires infra**: Docker is not installed on this VM, so the compose stack was not run here. |
| 15 | Environment variable example | Fully | `.env.example`, no secrets |
| 16 | API documentation | Fully | API.md |
| 17 | Architecture documentation | Fully | ARCHITECTURE.md |
| 18 | Deployment guide | Fully | DEPLOYMENT.md |
| 19 | Security documentation | Fully | SECURITY.md |
| 20 | Known limitations and outstanding tasks | Fully | This file |

## Master prompt sections (1–20)

- **§1 Role / §2 Vision** — Fully (product scope implemented as Phase 1).
- **§3 Autonomous intelligence** — Fully for the supported task set: plan → agents → tools → verify → retry → escalate → audit end-to-end, plus cross-department workflows, proactive monitors, governed autonomy and agent challenge (Phase 6). Cross-system investigation works for the 4 connected systems (Gmail/Drive, Outlook/OneDrive, Slack, GitHub) via Phase 4 sync; CRM/support-system investigation awaits their connectors (planned, template documented).
- **§4 Memory & knowledge engine** — Fully for Phase 2 scope: hybrid retrieval (vector + FTS5 + TF-IDF, RRF, per-signal scores, relevance floor), structured data, KG nodes/edges with provenance + confidence (regex/NER-lite extraction — spaCy not installable here; misses/false positives possible), temporal/versioned facts, provenance, conversation + decision + workflow memory, conflict detection, company profile context. Neural embeddings are the open item: the active backend here is hashed TF-IDF (1024-d), not MiniLM — see below. Full KG reasoning (multi-hop inference) is Phase 3+.
- **§5 Model engine** — Partially: router + abstraction + catalog of all 9 named families (Ergo, Nova, Qwen, DeepSeek, Mistral, Gemma, Llama, gpt-oss, Nemotron) **plus Anthropic Claude and Google Gemini** (Phase 5, best-of-best rule: open-source first where genuinely best, closed/paid where clearly better, always optional) with honest availability and per-family context limits; hard tasks route best-first Ergo → Claude → Gemini → OpenAI → Ollama → local, sensitive data local-only. Only local runs without keys; OpenAI/Ollama/Bedrock/Claude/Gemini **require credentials**. Router decisions are persisted and evaluated by our own 5-task harness (mean accuracy 1.00 on this machine, no external keys) with `best_available` recorded per run — no public-benchmark claims, no invented scores.
- **§6 Training Centre** — Fully for Phase 5 scope: datasets, versioning, cleaning/dedup/PII flagging **+ redaction**, quality reports, schema detection, retention policies + purge, approval gate, local adapter jobs (real TF-IDF classifier, evaluated with accuracy + macro-F1 + per-label + RAG recall@k, progress + logs, MLflow-style run tracking in-DB), deployment approval gate, A/B routing + completion (winner deploys), drift alerts, deployed adapter actually classifying Brain questions, export, deletion (artefacts + unshared embeddings removed), consent flags (default OFF, enforced — cloud/HF jobs blocked without consent), job history, eval reports, `scripts/eval_training.py`. Cloud fine-tuning (Bedrock/OpenAI/Gemini) is defined with a USD cost estimate and **requires credentials + infra**, failing honestly without them; Anthropic has no general fine-tune API. HF LoRA (transformers + peft) **requires GPU/infra**: pip dry-run 2026-12-05 resolved transformers 5.26.0 / peft 0.22.0 / torch 2.15.0 + ~30 CUDA packages (several GB), not installed here, no GPU — never faked. Full fine-tuning of an Ergo-class model locally is not possible and is documented as such in the UI and here. HF `datasets` library (Apache-2.0) is installed and used for eval-set handling.
- **§7 Agent ecosystem** — Fully: all 15 agents registered with responsibilities/tools/model preferences/limits and **all 15 implemented** with real handlers driven through the orchestrator (Phase 6 adds Executive, Engineering, Procurement, Operations, Security). Central LangGraph orchestrator, parallel independent steps, no infinite loops (max steps, sequential fallback audit-logged).
- **§8 Secure tool execution** — Fully for Phase 3 scope: approved actions now EXECUTE the safe subset with verification (send_email → outbox .eml, or SMTP only if configured; create_document / update_company_profile / export_data → real artefacts; delete_document → second confirmation + soft-delete only). `transfer_money` / `change_permissions` are never executed; re-approval returns 400 and executes once.
- **§9 Connected ecosystem** — Partially (Phase 4): generic connector framework (vault-only credentials, HMAC-signed OAuth state, verify-before-connected, incremental sync with cursor + dedup, tenacity retry on 429/5xx, sync logs, webhook HMAC verification) + 4 working connectors (Google Workspace, Microsoft 365, Slack, GitHub) with real OAuth flows (google-auth-oauthlib, msal) and real REST parsing. **Live sync has NOT been tested against the live services here** — no OAuth credentials exist on this VM; tests run the same sync code against httpx MockTransport stub servers returning real provider JSON. The other 11 systems remain planned-only, with a documented template (backend/CONNECTOR_TEMPLATE.md) to add one. Hourly incremental sync is scheduled via APScheduler; sync enqueues a persistent worker job by default.
- **§10 Autonomy, self-improvement, reliability** — Fully for the shipped scope: outcome tracking, router-decision log, metrics endpoint (jobs, DLQ count, avg step latency, retry rate, verified executions, **monitors/alerts/eval counts — Phase 6**), retries/backoff, idempotency, persistent state, failure states, background workers (in-process, tested; Celery prod path wired), DLQ, failure-injection tests, per-step timeline + checkpoints, **continuous eval loop with recorded recommendations (never auto-applied), proactive monitors, agent challenge**. Load tests still not written (see §15).
- **§11 Security & governance** — Partially: see SECURITY.md. SSO/MFA, RLS enforcement, rate limiting, vuln scanning, backup/DR are **requires manual review / not implemented**. No compliance claimed.
- **§12 Product design & UX** — Fully for Phase 1: 12 nav areas + Decisions + Company Memory pages, black/white/neutral design, no gradients/emoji, onboarding flow, command box, task/approval/citation views.
- **§13 Technical architecture** — Fully (documented; see ARCHITECTURE.md).
- **§14 Data architecture & multi-tenancy** — Fully in code; RLS enablement is a manual step.
- **§15 Testing & QA** — Partially: 151 tests + 60-step e2e (see deliverable 13). Load tests and frontend E2E (Playwright) are not yet written; failure-injection covers retry-then-succeed and permanent-failure → DLQ.
- **§16 Implementation strategy** — **All 6 phases complete per their definitions.** Phase 6 (final) delivered cross-department workflows, proactive monitoring, business KPIs, governed autonomy, continuous evaluation and advanced coordination. Per the user's direction for this and all remaining phases: mature OSS is used as dependencies (now also HF `datasets` Apache-2.0 — see ARCHITECTURE.md licence table), never vendored or claimed as ours; and per the widened rule, the **best of the best** tools are used whether open or closed — open-source first where genuinely best, closed/paid (Claude, Gemini, Ergo/Bedrock) as optional providers behind the router, never hard-required; shipping a working product ASAP takes priority over perfection, with honest fallbacks when a library cannot run here.
- **§17 Development rules** — Followed: repo inspected first (greenfield), no mock core data, no dead buttons, no secrets in code, env-based config, structured logs, error handling, README maintained.
- **§18 Deliverables** — See table above.
- **§19 Acceptance criteria** — Fully: **60-step flow passes** (53 Phases 1–5 + 7 Phase 6: cross-department retention workflow 6/6, 15/15 agents, monitor → alert task, KPIs from real data, policy flip auto → approval, challenge flags unsupported claim, eval loop records 5 new runs); cross-tenant denial verified at every phase.
- **§20 Final product standard** — Shipped as the Phase 6 final release: accuracy (cited, verified, challenged answers), speed (local-first routing, parallel steps), security (tenant isolation, vault, approval gates, injection defence), reliability (workers, retries, DLQ, checkpoints), explainability (decisions, evidence, timelines, eval history), cost efficiency (router cost/latency estimates, local-first), ease of use (12 nav areas + Decisions/Memory/Workflows/Analytics), scalability (worker + Celery prod paths, Postgres/pgvector DDL), maintainability (modular app, migrations, docs). Scale to thousands of employees still needs the items listed under Known limitations (live integrations, SSO/MFA, neural embeddings, load testing).

## Known limitations

1. Default answers are extractive, not generative — quality depends on document coverage.
2. Entity extraction is regex-based (Phase 2); expect misses/false positives. spaCy was not installed (same torch/size problem as sentence-transformers).
3. **Embeddings are the hashed TF-IDF fallback, not MiniLM.** `sentence-transformers` was attempted twice: first install failed with `ENOSPC` (pip used /tmp, a 512 MB tmpfs); the retry with `TMPDIR` on the home disk was still downloading torch after ~35 min and was stopped so it could not mutate the venv mid-verification. The code auto-switches to MiniLM when installed and re-indexes stored vectors on backend change; until then semantic quality is below MiniLM and unrelated queries can score ~0.03 by hash collision (mitigated by the 0.05 relevance floor and 1024-d space).
4. Training adapter needs ≥4 labelled examples across ≥2 labels.
5. Background workers: the in-process worker runs and is tested here; the Celery worker needs Redis (docker-compose provides it) and was NOT run here — no Redis server on this VM.
6. SQLite FTS5 ranking is used in dev/test; Postgres uses GIN tsvector + pgvector `vector(384)` (migrations/002) — the pgvector index has NOT been exercised here (no Postgres on this VM).
7. Email: without SMTP_* configured, send_email writes to the tenant outbox only and is labelled as such — it is NOT sent to the recipient. `transfer_money` / `change_permissions` are never executed in Phase 3.
8. No git repo was initialised in this delivery (no remote configured; nothing pushed).

## Phase 4 notes / known limitations (added)

9. **Live integrations are untested against live services.** The 4 connectors
   use real OAuth flows and real REST parsing, but no Google/Microsoft/Slack/
   GitHub credentials exist on this VM, so no live call has ever been made.
   To go live a user must create OAuth apps, set OAUTH_REDIRECT_BASE to the
   public URL, register `.../api/v1/webhooks/oauth/{provider}/callback`, and
   complete OAuth in the UI. Until then every status is honestly
   disconnected/not_configured.
10. Webhook events are stored tenant-less (audit only) until a workspace maps
    a Slack team / GitHub org to itself — the signature is verified, but the
    event is not yet routed into a tenant's knowledge base.
11. `cryptography` was downgraded 51.0.0 → 50.0.2 by the google-auth install
    (requirements.txt pinned to the installed version); Fernet behaviour is
    unchanged and the vault tests pass.
12. msal emits a DeprecationWarning (`get_authorization_request_url` →
    `initiate_auth_code_flow`); the current call still works and is kept
    for now.
## Phase 5 notes / known limitations (added)

14. **RAG recall@k is None when there are no document-sourced examples.**
    The held-out labelled examples in the sample data are `source_document:
    "labelled"`, so there is no retrievable source chunk to check against;
    the eval reports this honestly (`evaluated: 0`) instead of inventing a
    recall number. With document-sourced examples it is measured for real.
15. **HF LoRA was attempted, not installed.** Pip `--dry-run` 2026-12-05
    resolved transformers 5.26.0 / peft 0.22.0 / torch 2.15.0 + ~30 CUDA
    packages (several GB); no GPU on this VM. The `hf_lora` job type is
    defined and fails honestly. HF `datasets` (5.2.0, no torch dependency)
    DID install and is used for eval-set handling.
16. **Best-of-best providers are registered, not run here.** Claude and
    Gemini are in the catalog and the router's best-first chain, but no
    API keys exist on this VM, so no call to either has ever been made.
    Their `complete()` implementations are real httpx calls to the
    vendors' APIs (Anthropic Messages API, Gemini generateContent) and
    will only run when a key is configured.
17. **Adapter accuracy on the tiny sample set is modest** (0.6667 accuracy,
    macro-F1 0.5556, pricing F1 0.0 on 3 test examples) — that is a real
    measurement on 8 labelled examples, not a claim of a good model. More
    labelled data is what improves it.
18. **Startup is slower with the heavier imports** (datasets/pandas):
    uvicorn took ~15s to reach "Application startup complete" in the
    live-boot check (vs a few seconds before). Tests are unaffected.
19. Live HTTP checks on this VM must bypass the sandbox egress proxy
    (httpx `trust_env=False` / `NO_PROXY`); curl to localhost fails here
    for proxy reasons, not because the app is down.

## Phase 6 notes / known limitations (added — FINAL)

17. **Workflows run synchronously over HTTP in this release.** A
    retention workflow takes seconds on the sample data; a long workflow
    over a large tenant should be enqueued as a `workflow_run` worker job
    (the dispatch kind exists and is tested) rather than run inline.
18. **KPIs are computed from uploaded CSVs/memos only.** No live CRM,
    accounting or support-system feed exists until those connectors are
    built; with no usable data the KPI endpoint returns an empty list and
    an explicit note, never invented numbers. Monthly revenue trend needs
    dated invoice rows spanning 2+ months; the sample data spans Sep–Nov
    2026.
19. **Monitors are hourly/daily via APScheduler + worker jobs**, and the
    scheduler is only started by the app entrypoint — in tests monitors are
    run on demand. The eval loop re-runs the 5-task router harness; it
    does not re-train anything and never applies recommendations.
20. **No new third-party dependencies in Phase 6.** It composes Phases
    1–5 (LangGraph, Celery, tenacity, google/msal/slack/PyGithub, HF
    `datasets`, scikit-learn). Best-of-best closed providers (Claude,
    Gemini, Ergo/Bedrock) remain optional behind the router, never
    hard-required, never called without keys.

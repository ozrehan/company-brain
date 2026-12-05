"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type DocumentItem } from "@/lib/api";
import { HelpHint, humanize, statusWords, titleCase } from "@/components/plain";
import { PageHeader, SectionHeading, StatCard } from "@/components/ui";

interface Version { id: string; version: number; status: string; example_count: number; dedup_removed: number; pii_flagged: boolean; pii_types: string[]; quality_report: Record<string, unknown>; schema: Record<string, unknown>; }
interface Dataset { id: string; name: string; description: string | null; consent_given: boolean; retention_days: number | null; pii_redact: boolean; source_document_ids: string[]; versions: Version[]; }
interface Job { id: string; name: string; job_type: string; status: string; baseline_accuracy: number | null; adapter_accuracy: number | null; f1_score: number | null; per_label: Record<string, { precision: number; recall: number; f1: number }>; recall_at_k: Record<string, unknown>; progress: number; logs: { step: string; detail: string }[]; deployment_status: string; cloud_provider: string | null; cloud_cost_estimate: number | null; eval_report: Record<string, unknown>; error: string | null; }
interface AB { id: string; job_a_id: string; job_b_id: string; traffic_split_b: number; status: string; winner_job_id: string | null; metrics: Record<string, number>; }
interface Drift { id: string; dataset_id: string | null; metric: string; delta: number | null; detail: Record<string, unknown>; }

export default function TrainingPage() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [abs, setAbs] = useState<AB[]>([]);
  const [drift, setDrift] = useState<Drift[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const [piiRedact, setPiiRedact] = useState(false);
  const [retention, setRetention] = useState("");
  const [jobType, setJobType] = useState("local_adapter");
  const [labels, setLabels] = useState("text,label\nCustomer churn rose because support was slow,retention\nCustomers say the Pro tier price is too high,pricing\nAnnual leave is 20 days per year,policy\nRemote work is allowed two days per week,policy");
  const [busy, setBusy] = useState(false);

  async function load() {
    const ws = getWorkspaceId();
    if (!ws) { setError("Pick your company space first (top bar)."); setLoading(false); return; }
    try {
      const [d, j, docs, a, dr] = await Promise.all([
        api<Dataset[]>(`/api/v1/workspaces/${ws}/training/datasets`),
        api<Job[]>(`/api/v1/workspaces/${ws}/training/jobs`),
        api<DocumentItem[]>(`/api/v1/workspaces/${ws}/documents`),
        api<AB[]>(`/api/v1/workspaces/${ws}/training/ab-tests`),
        api<Drift[]>(`/api/v1/workspaces/${ws}/training/drift-alerts`),
      ]);
      setDatasets(d); setJobs(j); setDocs(docs); setAbs(a); setDrift(dr);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

  function parseLabels(): { text: string; label: string }[] {
    return labels.split("\n").slice(1).map((line) => {
      const i = line.lastIndexOf(",");
      return i > 0 ? { text: line.slice(0, i).trim(), label: line.slice(i + 1).trim() } : null;
    }).filter(Boolean) as { text: string; label: string }[];
  }

  async function createDataset() {
    const ws = getWorkspaceId();
    if (!ws || !name.trim()) return;
    setBusy(true); setMsg(null);
    try {
      await api(`/api/v1/workspaces/${ws}/training/datasets`, {
        method: "POST",
        body: JSON.stringify({ name, source_document_ids: docs.map((d) => d.id), consent_given: consent, pii_redact: piiRedact, retention_days: retention ? parseInt(retention, 10) : null, examples: parseLabels() }),
      });
      setName(""); setRetention(""); await load();
      setMsg("Teaching set created. Its first version is waiting for approval before any teaching can start.");
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  }

  async function act(path: string, method = "POST", body?: unknown) {
    const ws = getWorkspaceId();
    if (!ws) return;
    try { await api(`/api/v1/workspaces/${ws}${path}`, { method, body: body ? JSON.stringify(body) : undefined }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }

  async function train(vId: string, vVersion: number) {
    const ws = getWorkspaceId();
    if (!ws) return;
    try {
      await api(`/api/v1/workspaces/${ws}/training/jobs?version_id=${vId}`, { method: "POST", body: JSON.stringify({ name: `${jobType} v${vVersion}`, job_type: jobType, cloud_provider: jobType === "cloud_finetune" ? "bedrock" : undefined }) });
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
  }

  const deployed = jobs.filter((j) => j.status === "deployed");
  const completed = jobs.filter((j) => j.status === "completed");

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Training Centre" title="Teach the Brain" intro="Show the Brain labelled examples so it sorts your company's questions your way — pricing from retention, for example. Nothing trains or goes live without approval." />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="Teaching sets" value={`${datasets.length}`} />
        <StatCard label="Teaching runs" value={`${jobs.length}`} />
        <StatCard label="Versions live now" value={`${deployed.length}`} />
        <StatCard label="Warnings" value={`${drift.length}`} sub={drift.length ? "Check them before teaching again" : "No warnings"} />
      </div>

      <div className="grid md:grid-cols-2 gap-3">
        {[
          ["What training does", "Teaches the Brain to sort things — which kind of question is this? It learns only from examples you label, and is tested and scored before it ever goes live."],
          ["What it does NOT do", "It never changes any facts. Answers still come from your documents. Your examples train only your company's Brain — never another company's, and never a cloud model unless you tick the box below."],
          ["Approval is needed, twice", "A teaching set must be approved before training starts, and a trained version approved again before it goes live. Nothing here happens on its own."],
          ["Big-model training", "Fully retraining a large model needs cloud computers with graphics cards and your company's Amazon details. A cloud job will fail with that explanation until those details are added."],
        ].map(([t, b]) => (
          <div key={t} className="card p-4">
            <h2 className="font-medium text-sm">{t}</h2>
            <p className="text-sm text-muted mt-1">{b}</p>
          </div>
        ))}
      </div>
      <HelpHint title="New to this? Start here" href="/help#train">
        <p>1. Make a teaching set with a few labelled examples. 2. Get it approved. 3. Run the teaching. 4. Check the score. 5. Approve it to go live — or roll it back.</p>
      </HelpHint>

      <div className="border border-line rounded-lg p-4 bg-white space-y-3">
        <h2 className="font-medium">New teaching set (from your documents + labelled examples)</h2>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Teaching set name, e.g. Support question types" />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          I agree this teaching set may be used to train our company&apos;s own Brain (needed for cloud or advanced training)
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={piiRedact} onChange={(e) => setPiiRedact(e.target.checked)} />
          Remove personal details (emails, phone numbers, ID numbers) from the examples
        </label>
        <label className="flex items-center gap-2 text-sm">How long to keep this teaching set (days, optional)
          <input value={retention} onChange={(e) => setRetention(e.target.value)} placeholder="e.g. 365" className="w-28" />
        </label>
        <textarea value={labels} onChange={(e) => setLabels(e.target.value)} rows={5} className="w-full" placeholder="text,label per line" />
        <p className="text-xs text-muted">Labelled examples: one per line as “example text, type”. You need at least 4 examples across 2 types before teaching can start. Documents: {docs.length} uploaded ({docs.map((d) => d.filename).join(", ") || "none — upload documents in Company Knowledge first"}).</p>
        <button onClick={createDataset} disabled={busy || !name.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Create teaching set</button>
      </div>

      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {msg && <p className="text-sm border border-line rounded-lg p-3 bg-surface">{msg}</p>}

      <section>
        <SectionHeading title="Teaching sets & versions" />
        {datasets.length === 0 && !loading && <p className="text-sm text-muted">No teaching sets yet. Make your first one above.</p>}
        <div className="space-y-3">
          {datasets.map((d) => (
            <div key={d.id} className="border border-line rounded-lg p-4 bg-white">
              <div className="flex justify-between"><div className="font-medium">{d.name}</div><span className="text-xs text-muted">permission to train: {d.consent_given ? "given" : "not given"} · keep for: {d.retention_days ? `${d.retention_days} days` : "no limit set"} · personal details removed: {d.pii_redact ? "yes" : "no"}</span></div>
              {d.versions.map((v) => (
                <div key={v.id} className="text-sm mt-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span>Version {v.version} · {v.example_count} examples · {v.dedup_removed} repeated examples removed · personal details: {v.pii_flagged ? v.pii_types.join(", ") : "none found"} · </span>
                    <span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{statusWords(v.status)}</span>
                    {v.status === "awaiting_approval" && (
                      <>
                        <button onClick={() => act(`/training/datasets/${d.id}/versions/${v.id}/approve`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Approve — allow teaching</button>
                        <button onClick={() => act(`/training/datasets/${d.id}/versions/${v.id}/reject`)} className="border border-line text-xs px-2 py-1 rounded">Reject</button>
                      </>
                    )}
                    {v.status === "approved" && (
                      <>
                        <select value={jobType} onChange={(e) => setJobType(e.target.value)} className="text-xs border border-line rounded px-1 py-1">
                          <option value="local_adapter">Teach the Brain here (on this server)</option>
                          <option value="cloud_finetune">Train a big model in the cloud (Amazon)</option>
                          <option value="hf_lora">Advanced training (needs a graphics card)</option>
                        </select>
                        <button onClick={() => train(v.id, v.version)} className="border border-line text-xs px-2 py-1 rounded">Start teaching</button>
                      </>
                    )}
                  </div>
                  {v.quality_report && Object.keys(v.quality_report).length > 0 && (
                    <details className="mt-1"><summary className="text-xs cursor-pointer">Quality check details (optional)</summary>
                      <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{JSON.stringify({ quality: v.quality_report, schema: v.schema }, null, 2)}</pre>
                    </details>
                  )}
                </div>
              ))}
              <div className="flex gap-2 mt-3">
                <button onClick={() => act(`/training/datasets/${d.id}/check-drift`)} className="border border-line text-xs px-2 py-1 rounded">Check if examples have changed</button>
                <button onClick={async () => { const ws = getWorkspaceId(); if (!ws) return; const data = await api<unknown>(`/api/v1/workspaces/${ws}/training/datasets/${d.id}/export`); const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${d.name.replace(/\s+/g, "_")}.json`; a.click(); }} className="border border-line text-xs px-2 py-1 rounded">Download a copy</button>
                <button onClick={() => { if (confirm(`Delete teaching set ${d.name} and all its versions? Everything it learned is removed too.`)) act(`/training/datasets/${d.id}`, "DELETE"); }} className="border border-line text-xs px-2 py-1 rounded">Delete teaching set</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section>
        <SectionHeading title="Teaching runs & scores" />
        {jobs.length === 0 && <p className="text-sm text-muted">No teaching runs yet. Approve a teaching set version, then start teaching.</p>}
        <div className="space-y-3">
          {jobs.map((j) => (
            <div key={j.id} className="border border-line rounded-lg p-4 bg-white">
              <div className="flex justify-between"><div className="font-medium">{j.name} <span className="text-muted font-normal">· {j.job_type === "local_adapter" ? "taught here on this server" : j.job_type === "cloud_finetune" ? "big model in the cloud" : "advanced training"}</span></div><span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{statusWords(j.status)}</span></div>
              {j.progress > 0 && j.status === "running" && <div className="h-2 bg-neutral-100 rounded mt-2"><div className="h-2 bg-ink rounded" style={{ width: `${Math.round(j.progress * 100)}%` }} /></div>}
              {j.error && <p className="text-sm text-red-700 mt-2">{j.error}</p>}
              {j.cloud_cost_estimate != null && <p className="text-xs text-muted mt-1">Estimated cloud cost: about ${j.cloud_cost_estimate} ({j.cloud_provider})</p>}
              {(j.adapter_accuracy != null || j.f1_score != null) && (
                <p className="text-sm mt-2">Score before teaching: {j.baseline_accuracy != null ? `${Math.round(j.baseline_accuracy * 100)}% right` : "—"} → after teaching: {j.adapter_accuracy != null ? `${Math.round(j.adapter_accuracy * 100)}% right` : "—"}{j.f1_score != null ? ` · overall score ${j.f1_score.toFixed(2)} out of 1.00 (balances getting it right and not missing cases)` : ""}</p>
              )}
              {j.per_label && Object.keys(j.per_label).length > 0 && (
                <details className="mt-2"><summary className="text-xs cursor-pointer">Score per type (optional detail)</summary>
                  <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{Object.entries(j.per_label).map(([label, m]) => `${label}: ${Math.round(m.f1 * 100)}% score (right ${Math.round(m.precision * 100)}% of the time it guessed this, found ${Math.round(m.recall * 100)}% of the real ones)`).join("\n")}</pre>
                </details>
              )}
              {j.logs && j.logs.length > 0 && (
                <details className="mt-2"><summary className="text-xs cursor-pointer">What happened during the run ({j.logs.length} steps)</summary>
                  <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{j.logs.map((l) => `${l.step}: ${l.detail}`).join("\n")}</pre>
                </details>
              )}
              <div className="flex gap-2 mt-2 flex-wrap">
                {j.status === "completed" && j.deployment_status === "not_required" && <button onClick={() => act(`/training/jobs/${j.id}/request-deploy`)} className="border border-line text-xs px-2 py-1 rounded">Ask for approval to go live</button>}
                {j.deployment_status === "pending_approval" && <><button onClick={() => act(`/training/jobs/${j.id}/approve-deploy`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Approve — make it live</button><button onClick={() => act(`/training/jobs/${j.id}/reject-deploy`)} className="border border-line text-xs px-2 py-1 rounded">Reject — keep the old version</button></>}
                {j.status === "completed" && j.deployment_status !== "pending_approval" && j.deployment_status !== "rejected" && <button onClick={() => act(`/training/jobs/${j.id}/deploy`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Make it live</button>}
                {j.status === "deployed" && <button onClick={() => act(`/training/jobs/${j.id}/rollback`)} className="border border-line text-xs px-2 py-1 rounded">Go back to the previous version</button>}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section>
        <SectionHeading title="Try two versions side by side" />
        {deployed.length >= 2 && <p className="text-xs text-muted -mt-2 mb-2">2 live versions available</p>}
        {abs.length === 0 && <p className="text-sm text-muted">No side-by-side tests yet. Make two versions live, then start one to see which gets more right.</p>}
        {completed.length >= 1 && deployed.length >= 1 && (
          <button onClick={() => { const a = deployed[0] || completed[0]; const b = completed.find((j) => j.id !== a.id) || deployed[1]; if (a && b) act("/training/ab-tests", "POST", { job_a_id: a.id, job_b_id: b.id, traffic_split_b: 0.5 }); }} className="border border-line text-xs px-2 py-1 rounded mb-2">Start a side-by-side test (first two versions, half the questions each)</button>
        )}
        <div className="space-y-3">
          {abs.map((a) => (
            <div key={a.id} className="border border-line rounded-lg p-4 bg-white text-sm">
              <div>Version A: {jobs.find((j) => j.id === a.job_a_id)?.name || "first version"} vs Version B: {jobs.find((j) => j.id === a.job_b_id)?.name || "second version"} · {Math.round(a.traffic_split_b * 100)}% of questions go to B · {statusWords(a.status)} {a.winner_job_id && `· kept: ${jobs.find((j) => j.id === a.winner_job_id)?.name || "one version"}`}</div>
              {a.status === "active" && <div className="flex gap-2 mt-2"><button onClick={() => act(`/training/ab-tests/${a.id}/complete`, "POST", { winner_job_id: a.job_a_id })} className="border border-line text-xs px-2 py-1 rounded">Finish — keep version A</button><button onClick={() => act(`/training/ab-tests/${a.id}/complete`, "POST", { winner_job_id: a.job_b_id })} className="border border-line text-xs px-2 py-1 rounded">Finish — keep version B</button><button onClick={() => act(`/training/ab-tests/${a.id}/cancel`)} className="border border-line text-xs px-2 py-1 rounded">Stop the test</button></div>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="font-medium mb-3">Warnings: have your examples changed?</h2>
        {drift.length === 0 && <p className="text-sm text-muted">No warnings. If you add a new version of a teaching set with very different examples, use “Check if examples have changed” above.</p>}
        <div className="space-y-2">
          {drift.map((d) => (
            <div key={d.id} className="border border-line rounded-lg p-3 bg-white text-sm">Your new examples look different from the old ones ({humanize(d.metric)}{d.delta != null ? ` — changed by ${Math.round(d.delta * 100)}%` : ""}). Check them before teaching again.</div>
          ))}
        </div>
      </section>
    </div>
  );
}

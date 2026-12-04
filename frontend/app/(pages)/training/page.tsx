"use client";
import { useEffect, useState } from "react";
import { api, getWorkspaceId, type DocumentItem } from "@/lib/api";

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
    if (!ws) { setError("Select a workspace first (top bar)."); setLoading(false); return; }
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
      setMsg("Dataset created. Its first version is awaiting your approval before any training can run.");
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
      <h1 className="text-2xl font-semibold tracking-tight">Data &amp; Training Centre</h1>
      <div className="border border-line rounded-lg p-4 bg-surface text-sm space-y-2">
        <p><strong>Honest technique split.</strong> Changing facts use RAG + the knowledge graph (live). Stable behaviour uses a <strong>small local adapter</strong> — a TF-IDF + logistic-regression classifier trained on your labelled examples, versioned and evaluated (accuracy, macro-F1, per-label, RAG recall@5) before deployment.</p>
        <p>Full fine-tuning of large models (e.g. an Amazon Ergo-class model) requires cloud GPUs / Bedrock custom training and cannot run locally — a cloud job stays failed with that explanation until cloud credentials are configured. HF LoRA needs transformers + peft + torch + a GPU (several GB; not installed here).</p>
        <p>Your data never trains another tenant&apos;s model, and never trains shared/cloud models without your explicit opt-in (consent flag per dataset, default off).</p>
      </div>

      <div className="border border-line rounded-lg p-4 bg-white space-y-3">
        <h2 className="font-medium">New dataset (from uploaded documents + labelled examples)</h2>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Dataset name, e.g. Support triage labels" />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          I consent to this dataset being used to train a tenant-specific adapter (required for cloud / HF jobs)
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={piiRedact} onChange={(e) => setPiiRedact(e.target.checked)} />
          Redact PII (emails, phones, Aadhaar) in training examples
        </label>
        <label className="flex items-center gap-2 text-sm">Retention (days, optional)
          <input value={retention} onChange={(e) => setRetention(e.target.value)} placeholder="e.g. 365" className="w-28" />
        </label>
        <textarea value={labels} onChange={(e) => setLabels(e.target.value)} rows={5} className="w-full" placeholder="text,label per line" />
        <p className="text-xs text-muted">Labelled examples: CSV with header text,label. At least 4 examples across 2 labels are needed to train an adapter. Documents: {docs.length} uploaded ({docs.map((d) => d.filename).join(", ") || "none — upload documents in Company Knowledge first"}).</p>
        <button onClick={createDataset} disabled={busy || !name.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Create dataset</button>
      </div>

      {loading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {msg && <p className="text-sm border border-line rounded-lg p-3 bg-surface">{msg}</p>}

      <section>
        <h2 className="font-medium mb-3">Datasets &amp; versions</h2>
        {datasets.length === 0 && !loading && <p className="text-sm text-muted">No datasets yet.</p>}
        <div className="space-y-3">
          {datasets.map((d) => (
            <div key={d.id} className="border border-line rounded-lg p-4 bg-white">
              <div className="flex justify-between"><div className="font-medium">{d.name}</div><span className="text-xs text-muted">consent: {d.consent_given ? "given" : "not given"} · retention: {d.retention_days ? `${d.retention_days}d` : "none"} · PII redact: {d.pii_redact ? "on" : "off"}</span></div>
              {d.versions.map((v) => (
                <div key={v.id} className="text-sm mt-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span>v{v.version} · {v.example_count} examples · {v.dedup_removed} duplicates removed · PII: {v.pii_flagged ? v.pii_types.join(", ") : "none"} · </span>
                    <span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{v.status}</span>
                    {v.status === "awaiting_approval" && (
                      <>
                        <button onClick={() => act(`/training/datasets/${d.id}/versions/${v.id}/approve`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Approve</button>
                        <button onClick={() => act(`/training/datasets/${d.id}/versions/${v.id}/reject`)} className="border border-line text-xs px-2 py-1 rounded">Reject</button>
                      </>
                    )}
                    {v.status === "approved" && (
                      <>
                        <select value={jobType} onChange={(e) => setJobType(e.target.value)} className="text-xs border border-line rounded px-1 py-1">
                          <option value="local_adapter">Local adapter</option>
                          <option value="cloud_finetune">Cloud fine-tune (Bedrock)</option>
                          <option value="hf_lora">HF LoRA (GPU)</option>
                        </select>
                        <button onClick={() => train(v.id, v.version)} className="border border-line text-xs px-2 py-1 rounded">Train</button>
                      </>
                    )}
                  </div>
                  {v.quality_report && Object.keys(v.quality_report).length > 0 && (
                    <details className="mt-1"><summary className="text-xs cursor-pointer">Quality report &amp; schema</summary>
                      <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{JSON.stringify({ quality: v.quality_report, schema: v.schema }, null, 2)}</pre>
                    </details>
                  )}
                </div>
              ))}
              <div className="flex gap-2 mt-3">
                <button onClick={() => act(`/training/datasets/${d.id}/check-drift`)} className="border border-line text-xs px-2 py-1 rounded">Check drift</button>
                <button onClick={async () => { const ws = getWorkspaceId(); if (!ws) return; const data = await api<unknown>(`/api/v1/workspaces/${ws}/training/datasets/${d.id}/export`); const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${d.name.replace(/\s+/g, "_")}.json`; a.click(); }} className="border border-line text-xs px-2 py-1 rounded">Export data</button>
                <button onClick={() => { if (confirm(`Delete dataset ${d.name} and all its versions? Artefacts and embeddings are removed too.`)) act(`/training/datasets/${d.id}`, "DELETE"); }} className="border border-line text-xs px-2 py-1 rounded">Delete dataset</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="font-medium mb-3">Training jobs &amp; evaluation</h2>
        {jobs.length === 0 && <p className="text-sm text-muted">No jobs yet. Approve a dataset version, then train an adapter.</p>}
        <div className="space-y-3">
          {jobs.map((j) => (
            <div key={j.id} className="border border-line rounded-lg p-4 bg-white">
              <div className="flex justify-between"><div className="font-medium">{j.name} <span className="text-muted font-normal">· {j.job_type}</span></div><span className="text-xs px-2 py-1 rounded-full bg-neutral-100">{j.status}</span></div>
              {j.progress > 0 && j.status === "running" && <div className="h-2 bg-neutral-100 rounded mt-2"><div className="h-2 bg-ink rounded" style={{ width: `${Math.round(j.progress * 100)}%` }} /></div>}
              {j.error && <p className="text-sm text-red-700 mt-2">{j.error}</p>}
              {j.cloud_cost_estimate != null && <p className="text-xs text-muted mt-1">Cloud cost estimate: ${j.cloud_cost_estimate} ({j.cloud_provider})</p>}
              {(j.adapter_accuracy != null || j.f1_score != null) && (
                <p className="text-sm mt-2">Baseline {j.baseline_accuracy} → adapter {j.adapter_accuracy} · macro-F1 {j.f1_score} · RAG recall@5 {String((j.recall_at_k as Record<string, unknown>).recall ?? "—")}</p>
              )}
              {j.per_label && Object.keys(j.per_label).length > 0 && (
                <pre className="text-xs bg-surface border border-line rounded p-2 mt-2 overflow-auto">per-label: {JSON.stringify(j.per_label, null, 2)}</pre>
              )}
              {j.logs && j.logs.length > 0 && (
                <details className="mt-2"><summary className="text-xs cursor-pointer">Job logs ({j.logs.length})</summary>
                  <pre className="text-xs bg-surface border border-line rounded p-2 mt-1 overflow-auto">{j.logs.map((l) => `${l.step}: ${l.detail}`).join("\n")}</pre>
                </details>
              )}
              <div className="flex gap-2 mt-2 flex-wrap">
                {j.status === "completed" && j.deployment_status === "not_required" && <button onClick={() => act(`/training/jobs/${j.id}/request-deploy`)} className="border border-line text-xs px-2 py-1 rounded">Request deploy approval</button>}
                {j.deployment_status === "pending_approval" && <><button onClick={() => act(`/training/jobs/${j.id}/approve-deploy`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Approve deploy</button><button onClick={() => act(`/training/jobs/${j.id}/reject-deploy`)} className="border border-line text-xs px-2 py-1 rounded">Reject deploy</button></>}
                {j.status === "completed" && j.deployment_status !== "pending_approval" && j.deployment_status !== "rejected" && <button onClick={() => act(`/training/jobs/${j.id}/deploy`)} className="bg-ink text-white text-xs px-2 py-1 rounded">Deploy</button>}
                {j.status === "deployed" && <button onClick={() => act(`/training/jobs/${j.id}/rollback`)} className="border border-line text-xs px-2 py-1 rounded">Roll back</button>}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="font-medium mb-3">A/B tests {deployed.length >= 2 && <span className="text-xs text-muted">(2 deployed adapters available)</span>}</h2>
        {abs.length === 0 && <p className="text-sm text-muted">No A/B tests yet. Deploy two adapters, then start one.</p>}
        {completed.length >= 1 && deployed.length >= 1 && (
          <button onClick={() => { const a = deployed[0] || completed[0]; const b = completed.find((j) => j.id !== a.id) || deployed[1]; if (a && b) act("/training/ab-tests", "POST", { job_a_id: a.id, job_b_id: b.id, traffic_split_b: 0.5 }); }} className="border border-line text-xs px-2 py-1 rounded mb-2">Start A/B (first two jobs, 50/50)</button>
        )}
        <div className="space-y-3">
          {abs.map((a) => (
            <div key={a.id} className="border border-line rounded-lg p-4 bg-white text-sm">
              <div>A {a.job_a_id.slice(0, 8)} vs B {a.job_b_id.slice(0, 8)} · {Math.round(a.traffic_split_b * 100)}% to B · {a.status} {a.winner_job_id && `· winner ${a.winner_job_id.slice(0, 8)}`}</div>
              <div className="text-xs text-muted">Assignments: {JSON.stringify(a.metrics)}</div>
              {a.status === "active" && <div className="flex gap-2 mt-2"><button onClick={() => act(`/training/ab-tests/${a.id}/complete`, "POST", { winner_job_id: a.job_a_id })} className="border border-line text-xs px-2 py-1 rounded">Complete — A wins</button><button onClick={() => act(`/training/ab-tests/${a.id}/complete`, "POST", { winner_job_id: a.job_b_id })} className="border border-line text-xs px-2 py-1 rounded">Complete — B wins</button><button onClick={() => act(`/training/ab-tests/${a.id}/cancel`)} className="border border-line text-xs px-2 py-1 rounded">Cancel</button></div>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="font-medium mb-3">Drift alerts</h2>
        {drift.length === 0 && <p className="text-sm text-muted">No drift alerts. Create a second dataset version with a shifted label mix, then use “Check drift”.</p>}
        <div className="space-y-2">
          {drift.map((d) => (
            <div key={d.id} className="border border-line rounded-lg p-3 bg-white text-sm">{d.metric} · Δ {d.delta} · {JSON.stringify(d.detail)}</div>
          ))}
        </div>
      </section>
    </div>
  );
}

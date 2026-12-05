// Typed API client. JWT is stored in localStorage after login.
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("cb_token");
}
/** Tell every mounted component (e.g. the Topbar) that the signed-in
 * account or the selected company space just changed, so they re-load
 * instead of showing stale "not signed in / no space" state until a
 * full page reload. localStorage alone fires no event in this tab. */
export function emitAuthChange() {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent("cb-auth-changed"));
}
export function setToken(t: string | null) {
  if (typeof window === "undefined") return;
  if (t) localStorage.setItem("cb_token", t);
  else localStorage.removeItem("cb_token");
  emitAuthChange();
}
export function getWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("cb_workspace");
}
export function setWorkspaceId(id: string) {
  localStorage.setItem("cb_workspace", id);
  emitAuthChange();
}
export function clearWorkspaceId() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("cb_workspace");
  emitAuthChange();
}
/** Pick the stored workspace if it is still one of the user's spaces,
 * otherwise fall back to their first space (and remember it). Returns
 * null only when the user has no spaces at all. */
export function resolveWorkspaceId(workspaces: Workspace[]): string | null {
  if (typeof window === "undefined") return null;
  const stored = localStorage.getItem("cb_workspace");
  if (stored && workspaces.some((w) => w.id === stored)) return stored;
  if (workspaces.length > 0) {
    localStorage.setItem("cb_workspace", workspaces[0].id);
    return workspaces[0].id;
  }
  return null;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const token = getToken();
  const res = await fetch(`${API_URL}${path}`, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { msg = (await res.json()).detail || msg; } catch { /* keep default */ }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export interface Workspace { id: string; name: string; industry: string | null; description: string | null; role: string; is_demo?: boolean; }
/** Response for POST /api/v1/auth/demo — a no-login demo session. */
export interface DemoSession { access_token: string; token_type: string; user_id: string; email: string; workspace_id: string; workspace_name: string; is_demo: boolean; expires_in_minutes: number; }
export interface DocumentItem { id: string; filename: string; status: string; size_bytes: number; pii_flagged: boolean; pii_types: string[]; created_at: string; chunks: number; }
export interface Citation { document_id: string; document_name: string; chunk_id: string; text: string; score: number; vector?: number; tfidf?: number; fts?: number; graph_expanded?: boolean; }
export interface AskResult { answer: string; citations: Citation[]; provider: string; model: string; conversation_id: string; }
export interface TaskStep { id: string; agent_id: string; tool: string; status: string; input: Record<string, unknown>; output: Record<string, unknown>; error: string | null; attempts: number; started_at: string | null; finished_at: string | null; duration_ms: number | null; checkpoint: Record<string, unknown>; }
export interface TaskItem { id: string; title: string; objective: string; status: string; plan: unknown[]; result: string | null; needs_info_question: string | null; blocked_reason: string | null; created_at: string; steps: TaskStep[]; }
export interface AgentItem { id: string; name: string; responsibilities: string[]; tools: string[]; model_preference: string; status: string; }
export interface ApprovalItem { id: string; action: string; payload: Record<string, unknown>; status: string; task_id: string | null; created_at: string; }
export interface IntegrationItem { provider: string; name: string; scopes: string[]; status: string; last_sync_at: string | null; items_synced: number; last_error: string | null; sync_cursor: string | null; has_token: boolean; }
export interface SyncLogItem { id: string; status: string; items_synced: number; items_new: number; cursor: string | null; error: string | null; started_at: string | null; finished_at: string | null; }
export interface MemberItem { user_id: string; email: string; full_name: string; role: string; joined_at: string; }
export interface AlertItem { id: string; kind: string; message: string; evidence: Record<string, unknown>; task_id: string | null; status: string; created_at: string; }
export interface AuditRow { id: string; event: string; user_id: string | null; detail: Record<string, unknown>; created_at: string; }
export interface Metrics { tasks_total: number; tasks_completed: number; tasks_failed: number; tasks_partially_completed: number; tasks_awaiting_approval: number; tasks_needs_info: number; tasks_blocked_by_permissions: number; task_success_rate: number | null; approvals_total: number; approvals_pending: number; approvals_approved: number; audit_events: number; router_decisions_recorded: number; router_decisions_by_provider: Record<string, number>; jobs_total: number; jobs_done: number; jobs_dead_letter: number; jobs_queued: number; jobs_cancelled: number; avg_step_latency_ms: number | null; steps_total: number; steps_retried: number; retry_rate: number | null; executions_total: number; executions_verified: number; executions_failed: number; executions_blocked: number; monitors_total: number; monitors_enabled: number; alerts_open: number; alerts_total: number; eval_runs_total: number; eval_recommendations_open: number; }
export interface KpiItem { name: string; label: string; value: number | null; unit: string; trend: string; source: string; rows: number | null; previous_value?: number; }
export interface ConversationItem { id: string; title: string; created_at: string; }
export interface ConversationMessage { role: string; content: string; citations: Citation[]; }
export interface ConversationDetail { id: string; title: string; messages: ConversationMessage[]; }
export interface MemoryFactItem { id: string; kind: string; content: string; source_type: string; source_name: string | null; confidence: number; created_at: string; }
export interface EvalRunItem { task_type: string; provider: string; model: string; accuracy: number | null; latency_ms: number | null; est_cost: number | null; status: string; detail: string | null; created_at: string; }

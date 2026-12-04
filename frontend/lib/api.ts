// Typed API client. JWT is stored in localStorage after login.
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("cb_token");
}
export function setToken(t: string | null) {
  if (typeof window === "undefined") return;
  if (t) localStorage.setItem("cb_token", t);
  else localStorage.removeItem("cb_token");
}
export function getWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("cb_workspace");
}
export function setWorkspaceId(id: string) {
  localStorage.setItem("cb_workspace", id);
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

export interface Workspace { id: string; name: string; industry: string | null; description: string | null; role: string; }
export interface DocumentItem { id: string; filename: string; status: string; size_bytes: number; pii_flagged: boolean; pii_types: string[]; created_at: string; chunks: number; }
export interface Citation { document_id: string; document_name: string; chunk_id: string; text: string; score: number; vector?: number; tfidf?: number; fts?: number; graph_expanded?: boolean; }
export interface AskResult { answer: string; citations: Citation[]; provider: string; model: string; conversation_id: string; }
export interface TaskStep { id: string; agent_id: string; tool: string; status: string; input: Record<string, unknown>; output: Record<string, unknown>; error: string | null; attempts: number; started_at: string | null; finished_at: string | null; duration_ms: number | null; checkpoint: Record<string, unknown>; }
export interface TaskItem { id: string; title: string; objective: string; status: string; plan: unknown[]; result: string | null; needs_info_question: string | null; blocked_reason: string | null; created_at: string; steps: TaskStep[]; }
export interface AgentItem { id: string; name: string; responsibilities: string[]; tools: string[]; model_preference: string; status: string; }
export interface ApprovalItem { id: string; action: string; payload: Record<string, unknown>; status: string; task_id: string | null; created_at: string; }
export interface IntegrationItem { provider: string; name: string; scopes: string[]; status: string; last_sync_at: string | null; items_synced: number; last_error: string | null; sync_cursor: string | null; has_token: boolean; }
export interface SyncLogItem { id: string; status: string; items_synced: number; items_new: number; cursor: string | null; error: string | null; started_at: string | null; finished_at: string | null; }

"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, setToken, setWorkspaceId } from "@/lib/api";

export default function OnboardingPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"register" | "login">("register");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [wsName, setWsName] = useState("");
  const [industry, setIndustry] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  async function submitAuth() {
    setBusy(true); setError(null);
    try {
      const path = mode === "register" ? "/api/v1/auth/register" : "/api/v1/auth/login";
      const body = mode === "register"
        ? { email, full_name: name, password }
        : { email, password };
      const res = await api<{ access_token: string }>(path, { method: "POST", body: JSON.stringify(body) });
      setToken(res.access_token);
      setDone(mode === "register" ? "Account created. Now create your company workspace below." : "Signed in.");
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  }

  async function createWorkspace() {
    setBusy(true); setError(null);
    try {
      const ws = await api<{ id: string; name: string }>("/api/v1/workspaces", {
        method: "POST", body: JSON.stringify({ name: wsName, industry: industry || undefined }),
      });
      setWorkspaceId(ws.id);
      router.push("/");
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-6 max-w-xl">
      <h1 className="text-2xl font-semibold tracking-tight">Onboarding</h1>
      <ol className="text-sm text-muted list-decimal pl-5 space-y-1">
        <li>Create your account</li>
        <li>Create your company workspace</li>
        <li>Invite employees and set roles (Settings)</li>
        <li>Connect systems (Integrations) — optional in Phase 1</li>
        <li>Upload company documents (Company Knowledge)</li>
        <li>Ask the Brain a question (Ask AI)</li>
      </ol>

      <div className="border border-line rounded-lg p-4 bg-white space-y-3">
        <div className="flex gap-2">
          <button onClick={() => setMode("register")} className={`text-sm px-3 py-1.5 rounded-md ${mode === "register" ? "bg-ink text-white" : "border border-line"}`}>Create account</button>
          <button onClick={() => setMode("login")} className={`text-sm px-3 py-1.5 rounded-md ${mode === "login" ? "bg-ink text-white" : "border border-line"}`}>Sign in</button>
        </div>
        <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" type="email" />
        {mode === "register" && <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" />}
        <input value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password (min 8 characters)" type="password" />
        <button onClick={submitAuth} disabled={busy || !email || !password} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">
          {mode === "register" ? "Create account" : "Sign in"}
        </button>
      </div>

      {done && (
        <div className="border border-line rounded-lg p-4 bg-white space-y-3">
          <p className="text-sm">{done}</p>
          <input value={wsName} onChange={(e) => setWsName(e.target.value)} placeholder="Company name, e.g. Acme Corp" />
          <input value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Industry (optional)" />
          <button onClick={createWorkspace} disabled={busy || !wsName.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">Create workspace</button>
        </div>
      )}
      {error && <p className="text-sm text-red-700">{error}</p>}
    </div>
  );
}

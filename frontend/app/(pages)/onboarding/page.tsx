"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, getToken, getWorkspaceId, setToken, setWorkspaceId, type Workspace } from "@/lib/api";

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
  // What the button is actually doing right now. The first request after
  // the free server has slept can take ~30s to wake it up, so the button
  // must say so — a disabled button with no message looks stuck/broken.
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  // After signing in: the spaces this account already has (may be empty).
  const [mySpaces, setMySpaces] = useState<Workspace[] | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  // No-login demo: a fresh seeded demo company space, no account needed.
  const [demoBusy, setDemoBusy] = useState(false);

  // If this browser is already signed in, show their spaces straight away
  // instead of making them sign in again or create a duplicate space.
  useEffect(() => {
    if (!getToken()) return;
    api<Workspace[]>("/api/v1/workspaces")
      .then((list) => {
        setSignedIn(true);
        setMySpaces(list);
        if (list.length > 0 && !getWorkspaceId()) setWorkspaceId(list[0].id);
      })
      .catch(() => setSignedIn(true));
    /* eslint-disable-next-line react-hooks/exhaustive-deps */
  }, []);

  function goHome() { router.push("/"); }

  async function loadMySpacesAfterAuth(): Promise<Workspace[]> {
    const list = await api<Workspace[]>("/api/v1/workspaces");
    setMySpaces(list);
    return list;
  }

  async function submitAuth() {
    setBusy(true); setBusyLabel(mode === "register" ? "Creating your account…" : "Signing you in…"); setError(null);
    try {
      const path = mode === "register" ? "/api/v1/auth/register" : "/api/v1/auth/login";
      const body = mode === "register"
        ? { email, full_name: name, password }
        : { email, password };
      const res = await api<{ access_token: string }>(path, { method: "POST", body: JSON.stringify(body) });
      setToken(res.access_token);
      setSignedIn(true);
      const list = await loadMySpacesAfterAuth();
      if (mode === "login") {
        // Returning user: take them straight into their space. Never ask
        // someone who already has a space to create another one.
        if (list.length > 0) { setWorkspaceId(list[0].id); goHome(); return; }
        // Signed in but no space yet — fall through to the create form below.
        return;
      }
      // New account: if they already typed a company name, finish the whole
      // setup in this one click — account + space — and go to the dashboard.
      if (wsName.trim()) { await createWorkspace(); return; }
      // Otherwise show the create-space form below (mySpaces is now []).
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); setBusyLabel(null); }
  }

  async function createWorkspace() {
    setBusy(true); setBusyLabel("Creating your company space…"); setError(null);
    try {
      const ws = await api<{ id: string; name: string }>("/api/v1/workspaces", {
        method: "POST", body: JSON.stringify({ name: wsName, industry: industry || undefined }),
      });
      setWorkspaceId(ws.id);
      setMySpaces((prev) => [...(prev || []), { id: ws.id, name: ws.name, industry: industry || null, description: null, role: "owner" }]);
      goHome();
    } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); setBusyLabel(null); }
  }

  function continueToSpace(ws: Workspace) {
    setWorkspaceId(ws.id);
    goHome();
  }

  // No-login demo: one click mints a fresh demo user + a seeded demo
  // company space (Acme Corp) and drops straight into the dashboard.
  // No email, no password, no signup form; the session lasts 60 minutes
  // and the demo space is labelled Demo everywhere. Reuses the same
  // setToken/setWorkspaceId path as signup, so the Topbar picks the demo
  // space up at once with no reload.
  async function startDemo() {
    setDemoBusy(true); setError(null);
    try {
      const res = await api<{ access_token: string; workspace_id: string }>("/api/v1/auth/demo", { method: "POST" });
      setToken(res.access_token);
      setWorkspaceId(res.workspace_id);
      goHome();
    } catch (e) { setError(e instanceof Error ? e.message : "Could not start the demo"); }
    finally { setDemoBusy(false); }
  }

  return (
    <div className="space-y-6 max-w-xl">
      <h1 className="text-2xl font-semibold tracking-tight">Get started</h1>
      <p className="text-sm text-muted">Set up your company in about five minutes. A “company space” is your company&apos;s private area in Company Brain — everything in it belongs to your company only.</p>
      <ol className="text-sm text-muted list-decimal pl-5 space-y-1">
        <li>Create your account below.</li>
        <li>Create your company space — just your company&apos;s name.</li>
        <li>Upload your first document (Company Knowledge).</li>
        <li>Ask the Brain your first question (Ask AI).</li>
        <li>Add colleagues and choose what each person can do (Team &amp; Roles) — an admin does this later.</li>
        <li>Link apps you already use, such as Gmail or Slack (Integrations) — optional, needs your company&apos;s sign-in details.</li>
      </ol>
      <p className="text-sm text-muted">Already have an account? Use “Sign in”. New to the app? See the <a href="/help" className="underline">Help &amp; how-tos</a> page first.</p>

      <div className="border border-line rounded-lg p-4 bg-white space-y-3">
        <h2 className="font-medium">Just looking around?</h2>
        <p className="text-sm text-muted">Explore the demo — no account needed. You get a demo company space (Acme Corp) already filled with sample documents, so you can ask the Brain questions and try tasks right away. The demo lasts 60 minutes and nothing in it is saved to a real account.</p>
        <button onClick={startDemo} disabled={demoBusy || busy} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">
          {demoBusy ? "Creating your demo…" : "Explore the demo — no account needed"}
        </button>
        {demoBusy && <p className="text-sm text-muted" aria-live="polite">Creating your demo… This can take up to a minute the first time while the server wakes up — please wait, don&apos;t close the page.</p>}
      </div>

      {signedIn && mySpaces !== null && mySpaces.length > 0 && (
        <div className="border border-line rounded-lg p-4 bg-white space-y-3">
          <h2 className="font-medium">Your company spaces</h2>
          <p className="text-sm text-muted">Pick one to continue — you are already signed in.</p>
          <ul className="space-y-2">
            {mySpaces.map((ws) => (
              <li key={ws.id} className="flex items-center justify-between gap-3 text-sm border border-line rounded-md px-3 py-2">
                <span>{ws.name} <span className="text-muted">({ws.role})</span></span>
                <button onClick={() => continueToSpace(ws)} className="bg-ink text-white text-sm px-3 py-1.5 rounded-md">Continue</button>
              </li>
            ))}
          </ul>
          <p className="text-sm text-muted">Or create another space below.</p>
        </div>
      )}

      {!signedIn && (
        <div className="border border-line rounded-lg p-4 bg-white space-y-3">
          <div className="flex gap-2">
            <button onClick={() => setMode("register")} className={`text-sm px-3 py-1.5 rounded-md ${mode === "register" ? "bg-ink text-white" : "border border-line"}`}>Create account</button>
            <button onClick={() => setMode("login")} className={`text-sm px-3 py-1.5 rounded-md ${mode === "login" ? "bg-ink text-white" : "border border-line"}`}>Sign in</button>
          </div>
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" type="email" />
          {mode === "register" && <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" />}
          <input value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password (min 8 characters)" type="password" />
          {mode === "register" && (
            <input value={wsName} onChange={(e) => setWsName(e.target.value)} placeholder="Company name, e.g. Acme Corp (fills in your company space at the same time)" />
          )}
          <button onClick={submitAuth} disabled={busy || !email || !password || (mode === "register" && !name.trim())} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">
            {busy && busyLabel ? busyLabel : mode === "register" ? "Create account" : "Sign in"}
          </button>
          {busy && <p className="text-sm text-muted" aria-live="polite">{busyLabel} This can take up to a minute the first time while the server wakes up — please wait, don&apos;t close the page.</p>}
          {mode === "register" && <p className="text-xs text-muted">Tip: fill in the company name too and you go straight to your dashboard — no second step.</p>}
        </div>
      )}
      {signedIn && (
        <p className="text-sm text-muted">You are signed in{email ? ` as ${email}` : ""}. No need to create another account.</p>
      )}

      {signedIn && mySpaces !== null && (
        <div id="create-space" className="border border-line rounded-lg p-4 bg-white space-y-3">
          <h2 className="font-medium">{mySpaces.length === 0 ? "Create your company space" : "Create another company space"}</h2>
          <p className="text-sm text-muted">{mySpaces.length === 0 ? "Your account is ready. One last step: give your company space a name." : "Give the new company space a name."}</p>
          <input value={wsName} onChange={(e) => setWsName(e.target.value)} placeholder="Company name, e.g. Acme Corp" />
          <input value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Industry (optional)" />
          <button onClick={createWorkspace} disabled={busy || !wsName.trim()} className="bg-ink text-white text-sm px-4 py-2 rounded-md disabled:opacity-50">{busy && busyLabel ? busyLabel : "Create my company space"}</button>
          {busy && <p className="text-sm text-muted" aria-live="polite">{busyLabel} This can take up to a minute the first time while the server wakes up — please wait, don&apos;t close the page.</p>}
        </div>
      )}
      {error && <p className="text-sm text-red-700">{error}</p>}
    </div>
  );
}

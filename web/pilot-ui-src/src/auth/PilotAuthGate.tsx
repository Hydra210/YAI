import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { loginPilot, restorePilotSession } from "../api/liveAdapter";

export default function PilotAuthGate({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [checking, setChecking] = useState(true);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    restorePilotSession().then((ok) => { if (active) { setReady(ok); setChecking(false); } });
    return () => { active = false; };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try { await loginPilot(password); setPassword(""); setReady(true); }
    catch (err) { setError(err instanceof Error ? err.message : "Authentication failed."); }
    finally { setBusy(false); }
  }

  if (ready) return <>{children}</>;
  return <main className="pilot-auth-screen">
    <form className="pilot-auth-card" onSubmit={submit}>
      <div className="pilot-auth-icon"><ShieldCheck size={24} /></div>
      <div className="pilot-auth-eyebrow">YUKI / SECURE SYSTEM</div>
      <h1>Control Pilot</h1>
      <p>Authenticate with the same password used for the API keys page.</p>
      <label htmlFor="pilot-password">Pilot password</label>
      <div className="pilot-auth-input"><KeyRound size={17} /><input id="pilot-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Enter password" required /></div>
      {error && <div className="pilot-auth-error" role="alert">{error}</div>}
      <button type="submit" disabled={busy || checking || !password}>{busy ? "Authenticating…" : "Authenticate"}</button>
      <small>Secure session · HttpOnly cookie · CSRF protected</small>
    </form>
  </main>;
}
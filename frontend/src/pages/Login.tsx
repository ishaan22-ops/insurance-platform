import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { isStaff, useAuth } from "../auth";
import { Logo } from "../components/Layout";
import { ErrorBanner, Field, Notice } from "../components/ui";
import { useAction } from "../hooks";

export function Login() {
  const { session, login, notice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const action = useAction(login);
  const registered = (location.state as { registered?: string } | null)?.registered;

  if (session) return <Navigate to={isStaff(session.role) ? "/staff" : "/"} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const next = await action.run(email, password);
    if (next) {
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && from !== "/login" ? from : isStaff(next.role) ? "/staff" : "/", { replace: true });
    }
  }

  return (
    <div className="auth-page">
      <div className="card auth-card">
        <div className="brand"><Logo /> MotorCover</div>
        <h1 style={{ textAlign: "center", marginBottom: 6 }}>Sign in</h1>
        <p className="muted" style={{ textAlign: "center", marginTop: 0 }}>
          Customers and adjusters sign in here.
        </p>
        {notice && <Notice>{notice}</Notice>}
        {registered && <Notice kind="success">Account created for {registered}. Please sign in.</Notice>}
        <ErrorBanner error={action.error} />
        <form onSubmit={submit} className="stack">
          <Field label="Email" name="email">
            <input id="email" type="email" autoComplete="username" required value={email}
                   onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Password" name="password">
            <input id="password" type="password" autoComplete="current-password" required value={password}
                   onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <button className="btn primary" style={{ width: "100%" }} disabled={action.busy}>
            {action.busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="small muted" style={{ textAlign: "center", marginBottom: 0 }}>
          New customer? <Link to="/register">Create an account</Link>
        </p>
      </div>
    </div>
  );
}

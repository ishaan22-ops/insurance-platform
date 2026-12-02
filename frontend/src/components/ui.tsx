import type { ReactNode } from "react";

import type { ApiError } from "../api/client";
import { label, money } from "../format";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden /> {what}…
    </div>
  );
}

/** Shows an API error with its stable code, and field-level details when present. */
export function ErrorBanner({ error }: { error: ApiError | null | undefined }) {
  if (!error) return null;
  return (
    <div className="alert error" role="alert">
      <div>{error.message}</div>
      {error.details.length > 0 && (
        <ul>
          {error.details.map((d) => (
            <li key={d.field + d.message}>
              <strong>{d.field || "request"}</strong>: {d.message}
            </li>
          ))}
        </ul>
      )}
      {error.code && !error.code.startsWith("HTTP_") && <div className="code">{error.code}</div>}
    </div>
  );
}

export function Notice({ kind = "info", children }: { kind?: "info" | "success" | "error"; children: ReactNode }) {
  return <div className={`alert ${kind}`} role={kind === "error" ? "alert" : "status"}>{children}</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

const TONES: Record<string, string> = {
  ACTIVE: "ok", APPROVED: "ok", VALID: "ok", CLEARED: "ok", LOW: "ok", NOT_REQUIRED: "",
  SUBMITTED: "info", IN_REVIEW: "accent", PENDING: "warn", MEDIUM: "warn",
  REJECTED: "danger", CANCELLED: "danger", INVALID: "danger", HIGH: "danger", CONFIRMED_FRAUD: "danger",
  ERROR: "danger", EXPIRED: "", CLOSED: "",
};

export function StatusBadge({ value, text }: { value: string | null | undefined; text?: string }) {
  if (!value) return null;
  return <span className={`badge ${TONES[value] ?? ""}`}>{text ?? label(value)}</span>;
}

export function Money({ value }: { value: string | number | null | undefined }) {
  return <span className="money">{money(value)}</span>;
}

interface FieldProps {
  label: string;
  name: string;
  hint?: ReactNode;
  error?: string;
  full?: boolean;
  children: ReactNode;
}

/** Label + control + hint/error. The control's id must equal `name`. */
export function Field({ label: text, name, hint, error, full, children }: FieldProps) {
  return (
    <div className={`field${full ? " full" : ""}`}>
      <label htmlFor={name}>{text}</label>
      {children}
      {error ? <span className="error">{error}</span> : hint ? <span className="hint">{hint}</span> : null}
    </div>
  );
}

export function RiskMeter({ score }: { score: number }) {
  const color = score >= 0.7 ? "var(--danger)" : score >= 0.3 ? "var(--warn)" : "var(--ok)";
  return (
    <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={score}
         aria-label="Fraud risk score">
      <span style={{ width: `${Math.max(3, score * 100)}%`, background: color }} />
    </div>
  );
}

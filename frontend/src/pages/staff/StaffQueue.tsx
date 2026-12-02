import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../../api/endpoints";
import type { ClaimStatus } from "../../api/types";
import { Empty, ErrorBanner, Loading, Money, PageHeader, StatusBadge } from "../../components/ui";
import { dateTime, label } from "../../format";
import { useAsync, usePolling } from "../../hooks";

const TABS: (ClaimStatus | undefined)[] = ["SUBMITTED", "IN_REVIEW", undefined, "APPROVED", "REJECTED", "CLOSED"];

export function StaffQueue() {
  const navigate = useNavigate();
  const [status, setStatus] = useState<ClaimStatus | undefined>("SUBMITTED");
  const claims = useAsync(() => api.claims(status), [status]);
  usePolling(() => void claims.reload(), true, 5000);

  return (
    <>
      <PageHeader title="Claims queue" subtitle="Review, investigate and decide claims." />
      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t ?? "all"} role="tab" aria-selected={status === t}
                  className={`tab${status === t ? " active" : ""}`} onClick={() => setStatus(t)}>
            {t ? label(t) : "All"}
          </button>
        ))}
      </div>
      <ErrorBanner error={claims.error} />
      {claims.loading ? <Loading /> : !claims.data?.length ? (
        <div className="card"><Empty title="Nothing in this queue" /></div>
      ) : (
        <div className="card table-wrap" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th>Claim</th><th>Type</th><th className="num">Amount</th><th>Fraud risk</th><th>Review</th><th>Status</th><th>Submitted</th></tr>
            </thead>
            <tbody>
              {claims.data.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => navigate(`/staff/claims/${c.id}`)}>
                  <td><Link to={`/staff/claims/${c.id}`} className="mono">{c.claim_number}</Link>
                    <div className="small muted">{c.vehicle_registration_number}</div></td>
                  <td>{label(c.claim_type)}</td>
                  <td className="num"><Money value={c.claimed_amount} /></td>
                  <td>{c.fraud?.assessed
                    ? <StatusBadge value={c.fraud.risk_level} text={`${label(c.fraud.risk_level)} · ${c.fraud.risk_score?.toFixed(2)}`} />
                    : <span className="small muted">pending</span>}</td>
                  <td>{c.fraud && c.fraud.review_status !== "NOT_REQUIRED" && <StatusBadge value={c.fraud.review_status} />}</td>
                  <td><StatusBadge value={c.status} /></td>
                  <td className="small muted">{dateTime(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

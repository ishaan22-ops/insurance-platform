import { useState } from "react";
import { Link, useLocation, useParams } from "react-router";

import { api } from "../api/endpoints";
import { PremiumBreakdown } from "../components/Premium";
import { ErrorBanner, Field, Loading, Money, Notice, PageHeader, StatusBadge } from "../components/ui";
import { date, dateTime, label } from "../format";
import { useAction, useAsync } from "../hooks";

export function PolicyDetail() {
  const { policyId = "" } = useParams();
  const location = useLocation();
  const policy = useAsync(() => api.policy(policyId), [policyId]);
  const [message, setMessage] = useState<string | null>(
    (location.state as { purchased?: boolean } | null)?.purchased ? "Your policy is active. Welcome aboard!" : null,
  );
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const renew = useAction(api.renewPolicy);
  const cancel = useAction(api.cancelPolicy);

  if (policy.loading) return <Loading />;
  if (!policy.data) return <ErrorBanner error={policy.error} />;
  const p = policy.data;

  async function doRenew() {
    const updated = await renew.run(p.id);
    if (updated) {
      await policy.reload();
      setMessage(`Renewed until ${date(updated.end_date)}.`);
    }
  }

  async function doCancel() {
    const updated = await cancel.run(p.id, reason);
    if (updated) {
      await policy.reload();
      setCancelling(false);
      setMessage("Your policy has been cancelled.");
    }
  }

  return (
    <>
      <PageHeader
        title={`${p.vehicle.make} ${p.vehicle.model}`}
        subtitle={<><span className="mono">{p.policy_number}</span> · {p.vehicle.registration_number}</>}
        actions={
          <>
            <StatusBadge value={p.status} />
            {p.status === "ACTIVE" && <Link className="btn primary" to={`/claims/new?policy=${p.id}`}>File a claim</Link>}
          </>
        }
      />
      {message && <Notice kind="success">{message}</Notice>}
      <ErrorBanner error={renew.error ?? cancel.error} />

      <div className="grid cols-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>Cover</h2>
          <dl className="facts">
            <dt>Coverage</dt><dd>{label(p.coverage_type)}</dd>
            <dt>Current term</dt><dd>{date(p.start_date)} – {date(p.end_date)}</dd>
            <dt>IDV</dt><dd><Money value={p.idv} /></dd>
            <dt>Vehicle</dt><dd>{label(p.vehicle.vehicle_type)}, {p.vehicle.manufacture_year}, {p.vehicle.engine_cc} cc</dd>
            <dt>Claim-free years</dt><dd>{p.claim_free_years}</dd>
            {p.cancelled_at && <><dt>Cancelled</dt><dd>{dateTime(p.cancelled_at)} — {p.cancellation_reason}</dd></>}
          </dl>
          {p.status !== "CANCELLED" && (
            <div className="row" style={{ marginTop: 18 }}>
              <button className="btn" onClick={doRenew} disabled={renew.busy}>
                {renew.busy ? "Renewing…" : "Renew"}
              </button>
              {p.status === "ACTIVE" && !cancelling && (
                <button className="btn danger" onClick={() => setCancelling(true)}>Cancel policy</button>
              )}
            </div>
          )}
          {p.status !== "CANCELLED" && (
            <p className="small muted">Active policies can be renewed in the last 30 days of the term; expired ones within 90 days.</p>
          )}
          {cancelling && (
            <div className="stack" style={{ marginTop: 12 }}>
              <Field label="Why are you cancelling?" name="reason" hint="At least 3 characters">
                <input id="reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Vehicle sold" />
              </Field>
              <div className="row">
                <button className="btn danger" onClick={doCancel} disabled={cancel.busy || reason.trim().length < 3}>
                  Confirm cancellation
                </button>
                <button className="btn" onClick={() => setCancelling(false)}>Keep policy</button>
              </div>
            </div>
          )}
        </section>
        <section className="card">
          <h2>Premium (current term)</h2>
          <PremiumBreakdown premium={p.premium} />
        </section>
      </div>

      <section className="card">
        <h2>Terms</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>#</th><th>From</th><th>To</th><th className="num">IDV</th><th className="num">Premium</th></tr></thead>
            <tbody>
              {p.terms.map((t) => (
                <tr key={t.term_number}>
                  <td>{t.term_number}</td><td>{date(t.start_date)}</td><td>{date(t.end_date)}</td>
                  <td className="num"><Money value={t.premium.idv} /></td>
                  <td className="num"><Money value={t.premium.total_premium} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

import { useState } from "react";
import { Link, useParams } from "react-router";

import { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import type { Assessment, Claim, ClaimStatus } from "../../api/types";
import { DocumentList, Timeline } from "../../components/ClaimParts";
import { ErrorBanner, Field, Loading, Money, Notice, PageHeader, RiskMeter, StatusBadge } from "../../components/ui";
import { date, dateTime, label } from "../../format";
import { useAction, useAsync, usePolling } from "../../hooks";

async function loadAssessment(claimId: string): Promise<Assessment | null> {
  try {
    return (await api.assessments(claimId)).latest;
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null; // not assessed yet
    throw e;
  }
}

function FraudPanel({ claim, assessment }: { claim: Claim; assessment: Assessment | null }) {
  if (!assessment) {
    return <section className="card"><h2>Fraud assessment</h2><p className="muted">Waiting for fraud-service…</p></section>;
  }
  return (
    <section className="card">
      <div className="spread">
        <h2>Fraud assessment</h2>
        <StatusBadge value={assessment.risk_level} text={`${label(assessment.risk_level)} risk`} />
      </div>
      <div className="row" style={{ marginBottom: 6 }}>
        <span className="mono">{assessment.risk_score.toFixed(3)}</span>
        <div style={{ flex: 1 }}><RiskMeter score={assessment.risk_score} /></div>
      </div>
      <p className="small muted" style={{ marginTop: 0 }}>
        Version {assessment.version} · {assessment.source}{assessment.model ? ` (${assessment.model})` : ""} ·
        classified as {label(assessment.classification.category)}, {label(assessment.classification.severity).toLowerCase()} severity
      </p>
      {claim.fraud && claim.fraud.review_status !== "NOT_REQUIRED" && (
        <p>Review: <StatusBadge value={claim.fraud.review_status} /></p>
      )}
      {assessment.indicators.length === 0 ? (
        <p className="muted">No fraud indicators raised.</p>
      ) : (
        assessment.indicators.map((i) => (
          <div key={i.code} className="indicator">
            <strong>{label(i.code)}</strong>
            <span className="small">{i.detail}</span>
            <span className="small muted"> · evidence: {i.evidence_field}</span>
          </div>
        ))
      )}
      {/* In rules mode the explanation only restates the indicators above. */}
      {assessment.source === "llm" && (
        <p className="small" style={{ marginBottom: 0 }}>{assessment.explanation}</p>
      )}
    </section>
  );
}

export function StaffClaim() {
  const { claimId = "" } = useParams();
  const data = useAsync(async () => {
    const [claim, history, documents, assessment] = await Promise.all([
      api.claim(claimId), api.claimHistory(claimId), api.documents(claimId), loadAssessment(claimId),
    ]);
    return { claim, history, documents, assessment };
  }, [claimId]);
  const waiting = !!data.data && (!data.data.assessment
    || data.data.documents.some((d) => d.validation.status === "PENDING"));
  usePolling(() => void data.reload(), waiting);

  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const [notes, setNotes] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const transition = useAction(api.transition);
  const review = useAction(api.fraudReview);

  if (data.loading) return <Loading />;
  if (!data.data) return <ErrorBanner error={data.error} />;
  const { claim, history, documents, assessment } = data.data;

  async function move(to: ClaimStatus) {
    review.setError(null);
    const updated = await transition.run(claim.id, to, reason, to === "APPROVED" ? amount : undefined);
    if (updated) {
      await data.reload(); // confirm only once the page shows the new state
      setDone(`Claim moved to ${label(to).toLowerCase()}.`);
      setReason("");
    }
  }

  async function decide(outcome: "CLEARED" | "CONFIRMED_FRAUD") {
    transition.setError(null);
    if (await review.run(claim.id, outcome, notes)) {
      await data.reload();
      setDone(outcome === "CLEARED" ? "Fraud review cleared." : "Fraud confirmed; claim rejected.");
      setNotes("");
    }
  }

  const reviewPending = claim.fraud?.review_status === "PENDING"
    && (claim.status === "SUBMITTED" || claim.status === "IN_REVIEW");

  return (
    <>
      <PageHeader
        title={`Claim ${claim.claim_number}`}
        subtitle={<>{label(claim.claim_type)} · {claim.vehicle_registration_number} · policy {claim.policy_number}</>}
        actions={<><Link className="btn" to="/staff">Back to queue</Link><StatusBadge value={claim.status} /></>}
      />
      {done && <Notice kind="success">{done}</Notice>}
      <ErrorBanner error={transition.error ?? review.error} />

      <div className="grid cols-2" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>Claim</h2>
          <dl className="facts">
            <dt>Incident</dt><dd>{date(claim.incident_date)}{claim.incident_time && `, ${claim.incident_time.slice(0, 5)}`}</dd>
            <dt>Location</dt><dd>{claim.incident_location}</dd>
            <dt>Witnesses</dt><dd>{claim.witness_count ?? "not stated"}</dd>
            <dt>Claimed</dt><dd><Money value={claim.claimed_amount} /></dd>
            {claim.approved_amount && <><dt>Approved</dt><dd><Money value={claim.approved_amount} /></dd></>}
            <dt>FIR</dt><dd>{claim.fir_number ?? "none"}</dd>
            <dt>Submitted</dt><dd>{dateTime(claim.created_at)}</dd>
            {claim.decision_reason && <><dt>Decision</dt><dd>{claim.decision_reason}</dd></>}
          </dl>
          <p style={{ marginBottom: 0 }}>{claim.description}</p>
        </section>
        <FraudPanel claim={claim} assessment={assessment} />
      </div>

      {(claim.status !== "CLOSED") && (
        <section className="card">
          <h2>Decision</h2>
          {reviewPending && (
            <div className="stack" style={{ marginBottom: 18 }}>
              <Notice>This claim needs a fraud review before it can be approved.</Notice>
              <Field label="Review notes" name="notes" hint="Required, 3+ characters">
                <textarea id="notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
              <div className="row">
                <button className="btn primary" disabled={review.busy || notes.trim().length < 3} onClick={() => decide("CLEARED")}>
                  Clear review
                </button>
                <button className="btn danger" disabled={review.busy || notes.trim().length < 3} onClick={() => decide("CONFIRMED_FRAUD")}>
                  Confirm fraud &amp; reject
                </button>
              </div>
            </div>
          )}
          <div className="fields">
            {claim.status === "IN_REVIEW" && (
              <Field label="Approved amount (₹)" name="amount" hint={`Defaults to the claimed amount, ${Number(claim.claimed_amount).toLocaleString("en-IN")}`}>
                <input id="amount" type="number" min={1} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </Field>
            )}
            {(claim.status === "SUBMITTED" || claim.status === "IN_REVIEW") && (
              <Field label="Reason" name="reason" hint="Required to reject; shown to the customer">
                <input id="reason" value={reason} onChange={(e) => setReason(e.target.value)} />
              </Field>
            )}
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            {claim.status === "SUBMITTED" && (
              <button className="btn primary" disabled={transition.busy} onClick={() => move("IN_REVIEW")}>Start review</button>
            )}
            {claim.status === "IN_REVIEW" && (
              <button className="btn primary" disabled={transition.busy} onClick={() => move("APPROVED")}>Approve</button>
            )}
            {(claim.status === "SUBMITTED" || claim.status === "IN_REVIEW") && (
              <button className="btn danger" disabled={transition.busy} onClick={() => move("REJECTED")}>Reject</button>
            )}
            {(claim.status === "APPROVED" || claim.status === "REJECTED") && (
              <button className="btn" disabled={transition.busy} onClick={() => move("CLOSED")}>Close claim</button>
            )}
          </div>
        </section>
      )}

      <div className="grid cols-2" style={{ alignItems: "start", marginTop: 16 }}>
        <section className="card">
          <h2>Documents</h2>
          <DocumentList documents={documents} staff onChange={() => void data.reload()} />
        </section>
        <section className="card">
          <h2>History</h2>
          <Timeline entries={history} staff />
        </section>
      </div>
    </>
  );
}

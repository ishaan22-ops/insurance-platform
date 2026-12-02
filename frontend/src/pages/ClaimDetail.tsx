import { useLocation, useParams } from "react-router";

import { api } from "../api/endpoints";
import { DocumentList, Timeline, UploadDocument } from "../components/ClaimParts";
import { ErrorBanner, Loading, Money, Notice, PageHeader, StatusBadge } from "../components/ui";
import { date, label } from "../format";
import { useAsync, usePolling } from "../hooks";

const STEPS = ["SUBMITTED", "IN_REVIEW", "APPROVED", "CLOSED"] as const;

export function ClaimDetail() {
  const { claimId = "" } = useParams();
  const location = useLocation();
  const data = useAsync(async () => {
    const [claim, history, documents] = await Promise.all([
      api.claim(claimId), api.claimHistory(claimId), api.documents(claimId),
    ]);
    return { claim, history, documents };
  }, [claimId]);
  const pending = !!data.data?.documents.some((d) => d.validation.status === "PENDING");
  usePolling(() => void data.reload(), pending);

  if (data.loading) return <Loading />;
  if (!data.data) return <ErrorBanner error={data.error} />;
  const { claim, history, documents } = data.data;
  const open = claim.status === "SUBMITTED" || claim.status === "IN_REVIEW";
  const firNeeded = claim.claim_type === "THEFT" || Number(claim.claimed_amount) > 50000;
  const firOk = documents.some((d) => d.document_type === "FIR" && d.validation.status === "VALID");

  return (
    <>
      <PageHeader
        title={`Claim ${claim.claim_number}`}
        subtitle={`${label(claim.claim_type)} · ${claim.vehicle_registration_number} · policy ${claim.policy_number}`}
        actions={<StatusBadge value={claim.status} />}
      />
      {(location.state as { submitted?: boolean } | null)?.submitted && (
        <Notice kind="success">Claim received. Upload your documents below to speed up the review.</Notice>
      )}
      {claim.status === "REJECTED" && claim.decision_reason && (
        <Notice kind="error">Your claim was rejected: {claim.decision_reason}</Notice>
      )}
      {claim.status === "APPROVED" && (
        <Notice kind="success">Approved for <Money value={claim.approved_amount} />. Settlement is on its way.</Notice>
      )}

      <section className="card">
        <ol className="row" aria-label="Progress" style={{ listStyle: "none", padding: 0, margin: 0, gap: 6 }}>
          {STEPS.map((step, i) => {
            const reached = claim.status === "REJECTED"
              ? step === "SUBMITTED" || (step === "IN_REVIEW" && history.some((h) => h.to_status === "IN_REVIEW"))
              : STEPS.indexOf(claim.status as (typeof STEPS)[number]) >= i;
            return (
              <li key={step} className={`badge ${reached ? "accent" : ""}`}>{i + 1}. {label(step)}</li>
            );
          })}
        </ol>
      </section>

      <div className="grid cols-2" style={{ alignItems: "start", marginTop: 16 }}>
        <section className="card">
          <h2>Details</h2>
          <dl className="facts">
            <dt>Incident</dt><dd>{date(claim.incident_date)}{claim.incident_time && `, ${claim.incident_time.slice(0, 5)}`}</dd>
            <dt>Location</dt><dd>{claim.incident_location}</dd>
            <dt>Claimed</dt><dd><Money value={claim.claimed_amount} /></dd>
            {claim.approved_amount && <><dt>Approved</dt><dd><Money value={claim.approved_amount} /></dd></>}
            {claim.fir_number && <><dt>FIR</dt><dd>{claim.fir_number}</dd></>}
          </dl>
          <p style={{ marginBottom: 0 }}>{claim.description}</p>
        </section>
        <section className="card">
          <h2>History</h2>
          <Timeline entries={history} />
        </section>
      </div>

      <section className="card">
        <div className="spread"><h2>Documents</h2>{pending && <span className="small muted">Checking documents…</span>}</div>
        {firNeeded && !firOk && open && (
          <Notice>Please upload your FIR. The claim can't be approved without a valid FIR document.</Notice>
        )}
        <DocumentList documents={documents} />
        {open && (
          <div style={{ marginTop: 18 }}>
            <h3 style={{ marginBottom: 10 }}>Add a document</h3>
            <UploadDocument claimId={claim.id} firNeeded={firNeeded && !firOk} onUploaded={() => void data.reload()} />
          </div>
        )}
      </section>
    </>
  );
}

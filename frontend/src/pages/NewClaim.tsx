import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { api } from "../api/endpoints";
import type { ClaimType } from "../api/types";
import { Empty, ErrorBanner, Field, Loading, Notice, PageHeader } from "../components/ui";
import { date, label, today } from "../format";
import { useAction, useAsync } from "../hooks";

const TYPES: ClaimType[] = ["OWN_DAMAGE", "THEFT", "FIRE", "NATURAL_CALAMITY", "THIRD_PARTY", "GLASS"];
const FIR_THRESHOLD = 50000; // BR-CLM-02

export function NewClaim() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const policies = useAsync(() => api.policies("ACTIVE"), []);
  const [form, setForm] = useState({
    policy_id: params.get("policy") ?? "", claim_type: "OWN_DAMAGE" as ClaimType,
    incident_date: today(), incident_time: "", witness_count: "", incident_location: "",
    description: "", claimed_amount: "", fir_number: "",
  });
  const submit = useAction(api.submitClaim);
  const errors = submit.error?.fieldErrors() ?? {};
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  const firRequired = form.claim_type === "THEFT" || Number(form.claimed_amount) > FIR_THRESHOLD;
  const policyId = form.policy_id || policies.data?.[0]?.id || "";
  const selected = policies.data?.find((p) => p.id === policyId);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const claim = await submit.run({
      policy_id: policyId,
      claim_type: form.claim_type,
      incident_date: form.incident_date,
      incident_time: form.incident_time || null,
      witness_count: form.witness_count === "" ? null : Number(form.witness_count),
      incident_location: form.incident_location,
      description: form.description,
      claimed_amount: form.claimed_amount,
      fir_number: form.fir_number || null,
    });
    if (claim) navigate(`/claims/${claim.id}`, { state: { submitted: true } });
  }

  if (policies.loading) return <Loading />;
  if (!policies.data?.length) {
    return (
      <>
        <PageHeader title="File a claim" />
        <div className="card"><Empty title="You need an active policy to file a claim">
          <Link to="/policies/new">Buy a policy</Link>
        </Empty></div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="File a claim" subtitle="Tell us what happened. You can upload documents right after." />
      <form className="card stack" onSubmit={onSubmit} style={{ maxWidth: 760 }}>
        <ErrorBanner error={submit.error ?? policies.error} />
        <div className="fields">
          <Field label="Policy" name="policy_id" full
                 hint={selected && `Covered ${date(selected.start_date)} – ${date(selected.end_date)} · IDV ₹${Number(selected.idv).toLocaleString("en-IN")}`}>
            <select id="policy_id" value={policyId} onChange={set("policy_id")}>
              {policies.data.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.policy_number} — {p.vehicle.make} {p.vehicle.model} ({p.vehicle.registration_number})
                </option>
              ))}
            </select>
          </Field>
          <Field label="What happened?" name="claim_type">
            <select id="claim_type" value={form.claim_type} onChange={set("claim_type")}>
              {TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}
            </select>
          </Field>
          <Field label="Amount you're claiming (₹)" name="claimed_amount" error={errors.claimed_amount}>
            <input id="claimed_amount" type="number" required min={1} step="0.01" value={form.claimed_amount}
                   onChange={set("claimed_amount")} />
          </Field>
          <Field label="Date of incident" name="incident_date" error={errors.incident_date}
                 hint="Claims must be reported within 30 days">
            <input id="incident_date" type="date" required max={today()} value={form.incident_date}
                   onChange={set("incident_date")} />
          </Field>
          <Field label="Time (optional)" name="incident_time">
            <input id="incident_time" type="time" value={form.incident_time} onChange={set("incident_time")} />
          </Field>
          <Field label="Location" name="incident_location" error={errors.incident_location} full>
            <input id="incident_location" required minLength={3} value={form.incident_location}
                   onChange={set("incident_location")} placeholder="FC Road, Pune" />
          </Field>
          <Field label="Describe the incident" name="description" error={errors.description} full
                 hint="At least 10 characters. Mention the damage you can see.">
            <textarea id="description" required minLength={10} value={form.description} onChange={set("description")} />
          </Field>
          <Field label="Witnesses (optional)" name="witness_count">
            <input id="witness_count" type="number" min={0} max={50} value={form.witness_count}
                   onChange={set("witness_count")} />
          </Field>
          <Field label={`FIR number${firRequired ? "" : " (optional)"}`} name="fir_number" error={errors.fir_number}
                 hint={firRequired ? "Required for theft and for claims above ₹50,000" : undefined}>
            <input id="fir_number" required={firRequired} value={form.fir_number} onChange={set("fir_number")} />
          </Field>
        </div>
        {firRequired && (
          <Notice>An FIR is required for this claim. You'll also need to upload the FIR document before it can be approved.</Notice>
        )}
        <div className="row">
          <button className="btn primary" disabled={submit.busy}>{submit.busy ? "Submitting…" : "Submit claim"}</button>
          <Link className="btn" to="/claims">Cancel</Link>
        </div>
      </form>
    </>
  );
}

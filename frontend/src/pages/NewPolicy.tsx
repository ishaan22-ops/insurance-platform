import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { api } from "../api/endpoints";
import type { CoverageType, Quote, QuoteRequest, VehicleType } from "../api/types";
import { PremiumBreakdown } from "../components/Premium";
import { ErrorBanner, Field, PageHeader } from "../components/ui";
import { date, today } from "../format";
import { useAction } from "../hooks";

const thisYear = new Date().getFullYear();

export function NewPolicy() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    registration_number: "", vehicle_type: "PRIVATE_CAR" as VehicleType, make: "", model: "",
    manufacture_year: String(thisYear - 1), engine_cc: "1197", ex_showroom_price: "",
    coverage_type: "COMPREHENSIVE" as CoverageType, claim_free_years: "0", start_date: today(),
  });
  const [quote, setQuote] = useState<Quote | null>(null);
  const quoting = useAction(api.quote);
  const buying = useAction(api.buyPolicy);
  const error = buying.error ?? quoting.error;
  const errors = error?.fieldErrors() ?? {};

  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [key]: e.target.value }));
    setQuote(null); // any change invalidates the shown price
  };

  const request = (): QuoteRequest => ({
    vehicle: {
      registration_number: form.registration_number,
      vehicle_type: form.vehicle_type,
      make: form.make,
      model: form.model,
      manufacture_year: Number(form.manufacture_year),
      engine_cc: Number(form.engine_cc),
      ex_showroom_price: form.ex_showroom_price,
    },
    coverage_type: form.coverage_type,
    claim_free_years: Number(form.claim_free_years),
    start_date: form.start_date || null,
  });

  async function getQuote(e: FormEvent) {
    e.preventDefault();
    buying.setError(null);
    const result = await quoting.run(request());
    if (result) setQuote(result);
  }

  async function buy() {
    const policy = await buying.run(request());
    if (policy) navigate(`/policies/${policy.id}`, { state: { purchased: true } });
  }

  return (
    <>
      <PageHeader title="Buy a motor policy" subtitle="Get an instant quote. The premium is recalculated when you buy." />
      <div className="grid cols-2" style={{ alignItems: "start" }}>
        <form className="card stack" onSubmit={getQuote}>
          <ErrorBanner error={error} />
          <fieldset>
            <legend>Vehicle</legend>
            <div className="fields">
              <Field label="Registration number" name="registration_number" hint="e.g. MH12AB1234"
                     error={errors["vehicle.registration_number"]}>
                <input id="registration_number" required value={form.registration_number}
                       onChange={set("registration_number")} />
              </Field>
              <Field label="Vehicle type" name="vehicle_type">
                <select id="vehicle_type" value={form.vehicle_type} onChange={set("vehicle_type")}>
                  <option value="PRIVATE_CAR">Private car</option>
                  <option value="TWO_WHEELER">Two-wheeler</option>
                </select>
              </Field>
              <Field label="Make" name="make" error={errors["vehicle.make"]}>
                <input id="make" required value={form.make} onChange={set("make")} placeholder="Maruti" />
              </Field>
              <Field label="Model" name="model" error={errors["vehicle.model"]}>
                <input id="model" required value={form.model} onChange={set("model")} placeholder="Baleno" />
              </Field>
              <Field label="Year of manufacture" name="manufacture_year" error={errors["vehicle.manufacture_year"]}>
                <input id="manufacture_year" type="number" required min={1980} max={thisYear}
                       value={form.manufacture_year} onChange={set("manufacture_year")} />
              </Field>
              <Field label="Engine (cc)" name="engine_cc" error={errors["vehicle.engine_cc"]}>
                <input id="engine_cc" type="number" required min={50} max={8000} value={form.engine_cc}
                       onChange={set("engine_cc")} />
              </Field>
              <Field label="Ex-showroom price (₹)" name="ex_showroom_price" full
                     error={errors["vehicle.ex_showroom_price"]} hint="Between ₹30,000 and ₹1,00,00,000">
                <input id="ex_showroom_price" type="number" required min={30000} max={10000000} step="0.01"
                       value={form.ex_showroom_price} onChange={set("ex_showroom_price")} />
              </Field>
            </div>
          </fieldset>
          <fieldset>
            <legend>Cover</legend>
            <div className="fields">
              <Field label="Coverage" name="coverage_type">
                <select id="coverage_type" value={form.coverage_type} onChange={set("coverage_type")}>
                  <option value="COMPREHENSIVE">Comprehensive</option>
                  <option value="THIRD_PARTY_ONLY">Third-party only</option>
                </select>
              </Field>
              <Field label="Claim-free years" name="claim_free_years" hint="Earns a no-claim bonus of up to 50%">
                <input id="claim_free_years" type="number" min={0} max={50} value={form.claim_free_years}
                       onChange={set("claim_free_years")} />
              </Field>
              <Field label="Start date" name="start_date" error={errors.start_date} hint="Today or within 30 days">
                <input id="start_date" type="date" value={form.start_date} onChange={set("start_date")} />
              </Field>
            </div>
          </fieldset>
          <button className="btn primary" disabled={quoting.busy}>{quoting.busy ? "Calculating…" : "Get quote"}</button>
        </form>

        <section className="card" aria-live="polite">
          <h2>Your quote</h2>
          {quote ? (
            <div className="stack">
              <p className="muted" style={{ margin: 0 }}>
                {date(quote.start_date)} – {date(quote.end_date)} · vehicle age {quote.vehicle_age}{" "}
                {quote.vehicle_age === 1 ? "year" : "years"}
              </p>
              <PremiumBreakdown premium={quote.premium} />
              <button className="btn primary" onClick={buy} disabled={buying.busy} style={{ width: "100%" }}>
                {buying.busy ? "Issuing policy…" : "Buy this policy"}
              </button>
            </div>
          ) : (
            <p className="muted">Fill in your vehicle details and press “Get quote”.</p>
          )}
        </section>
      </div>
    </>
  );
}

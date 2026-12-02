import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../api/endpoints";
import type { Registration } from "../api/types";
import { Logo } from "../components/Layout";
import { ErrorBanner, Field } from "../components/ui";
import { useAction } from "../hooks";

const EMPTY = {
  full_name: "", email: "", password: "", phone: "", date_of_birth: "",
  line1: "", line2: "", city: "", state: "", pincode: "", driving_licence_number: "",
};

export function Register() {
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY);
  const action = useAction(api.register);
  const errors = action.error?.fieldErrors() ?? {};
  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body: Registration = {
      email: form.email,
      password: form.password,
      full_name: form.full_name,
      phone: form.phone,
      date_of_birth: form.date_of_birth,
      address: { line1: form.line1, line2: form.line2 || null, city: form.city, state: form.state,
                 pincode: form.pincode },
      driving_licence_number: form.driving_licence_number || null,
    };
    const customer = await action.run(body);
    if (customer) navigate("/login", { state: { registered: customer.email } });
  }

  return (
    <div className="auth-page">
      <div className="card auth-card wide">
        <div className="brand"><Logo /> MotorCover</div>
        <h1 style={{ textAlign: "center", marginBottom: 18 }}>Create your account</h1>
        <ErrorBanner error={action.error} />
        <form onSubmit={submit} className="stack">
          <fieldset>
            <legend>About you</legend>
            <div className="fields">
              <Field label="Full name" name="full_name" error={errors.full_name}>
                <input id="full_name" required value={form.full_name} onChange={set("full_name")} />
              </Field>
              <Field label="Date of birth" name="date_of_birth" error={errors.date_of_birth}
                     hint="You must be 18 or older.">
                <input id="date_of_birth" type="date" required value={form.date_of_birth}
                       onChange={set("date_of_birth")} />
              </Field>
              <Field label="Mobile number" name="phone" error={errors.phone} hint="Indian mobile, e.g. 98765 43210">
                <input id="phone" type="tel" required value={form.phone} onChange={set("phone")} />
              </Field>
              <Field label="Driving licence (optional)" name="driving_licence_number"
                     error={errors.driving_licence_number} hint="e.g. MH12 2015 0012345">
                <input id="driving_licence_number" value={form.driving_licence_number}
                       onChange={set("driving_licence_number")} />
              </Field>
            </div>
          </fieldset>
          <fieldset>
            <legend>Address</legend>
            <div className="fields">
              <Field label="Address line 1" name="line1" error={errors["address.line1"]} full>
                <input id="line1" required value={form.line1} onChange={set("line1")} />
              </Field>
              <Field label="Address line 2" name="line2" full>
                <input id="line2" value={form.line2} onChange={set("line2")} />
              </Field>
              <Field label="City" name="city" error={errors["address.city"]}>
                <input id="city" required value={form.city} onChange={set("city")} />
              </Field>
              <Field label="State" name="state" error={errors["address.state"]}>
                <input id="state" required value={form.state} onChange={set("state")} />
              </Field>
              <Field label="PIN code" name="pincode" error={errors["address.pincode"]}>
                <input id="pincode" required inputMode="numeric" maxLength={6} value={form.pincode}
                       onChange={set("pincode")} />
              </Field>
            </div>
          </fieldset>
          <fieldset>
            <legend>Sign-in details</legend>
            <div className="fields">
              <Field label="Email" name="email" error={errors.email}>
                <input id="email" type="email" autoComplete="username" required value={form.email}
                       onChange={set("email")} />
              </Field>
              <Field label="Password" name="password" error={errors.password}
                     hint="8+ characters with upper case, lower case and a digit.">
                <input id="password" type="password" autoComplete="new-password" required value={form.password}
                       onChange={set("password")} />
              </Field>
            </div>
          </fieldset>
          <div className="spread">
            <span className="small muted">Already registered? <Link to="/login">Sign in</Link></span>
            <button className="btn primary" disabled={action.busy}>
              {action.busy ? "Creating account…" : "Create account"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

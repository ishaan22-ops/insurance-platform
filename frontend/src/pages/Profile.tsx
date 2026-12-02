import { useEffect, useState, type FormEvent } from "react";

import { api } from "../api/endpoints";
import type { Customer } from "../api/types";
import { ErrorBanner, Field, Loading, Notice, PageHeader } from "../components/ui";
import { date } from "../format";
import { useAction, useAsync } from "../hooks";

export function Profile() {
  const me = useAsync(() => api.me(), []);
  const save = useAction(api.updateMe);
  const [saved, setSaved] = useState(false);
  const [form, setForm] = useState({ full_name: "", phone: "", line1: "", line2: "", city: "", state: "", pincode: "",
                                     driving_licence_number: "" });

  useEffect(() => {
    const c = me.data;
    if (!c) return;
    setForm({
      full_name: c.full_name, phone: c.phone ?? "", line1: c.address?.line1 ?? "", line2: c.address?.line2 ?? "",
      city: c.address?.city ?? "", state: c.address?.state ?? "", pincode: c.address?.pincode ?? "",
      driving_licence_number: c.driving_licence_number ?? "",
    });
  }, [me.data]);

  if (me.loading) return <Loading />;
  if (!me.data) return <ErrorBanner error={me.error} />;
  const current: Customer = me.data;
  const errors = save.error?.fieldErrors() ?? {};
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => {
    setSaved(false);
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const updated = await save.run({
      full_name: form.full_name,
      phone: form.phone,
      address: { line1: form.line1, line2: form.line2 || null, city: form.city, state: form.state, pincode: form.pincode },
      driving_licence_number: form.driving_licence_number || null,
    });
    if (updated) {
      setSaved(true);
      await me.reload();
    }
  }

  return (
    <>
      <PageHeader title="Profile" subtitle={`${current.email} · born ${date(current.date_of_birth)}`} />
      <form className="card stack" onSubmit={submit} style={{ maxWidth: 760 }}>
        {saved && <Notice kind="success">Profile updated.</Notice>}
        <ErrorBanner error={save.error} />
        <p className="small muted" style={{ margin: 0 }}>Email and date of birth can't be changed.</p>
        <div className="fields">
          <Field label="Full name" name="full_name" error={errors.full_name}>
            <input id="full_name" required value={form.full_name} onChange={set("full_name")} />
          </Field>
          <Field label="Mobile number" name="phone" error={errors.phone}>
            <input id="phone" required value={form.phone} onChange={set("phone")} />
          </Field>
          <Field label="Address line 1" name="line1" error={errors["address.line1"]} full>
            <input id="line1" required value={form.line1} onChange={set("line1")} />
          </Field>
          <Field label="Address line 2" name="line2" full>
            <input id="line2" value={form.line2} onChange={set("line2")} />
          </Field>
          <Field label="City" name="city"><input id="city" required value={form.city} onChange={set("city")} /></Field>
          <Field label="State" name="state"><input id="state" required value={form.state} onChange={set("state")} /></Field>
          <Field label="PIN code" name="pincode" error={errors["address.pincode"]}>
            <input id="pincode" required value={form.pincode} onChange={set("pincode")} />
          </Field>
          <Field label="Driving licence" name="driving_licence_number" error={errors.driving_licence_number}>
            <input id="driving_licence_number" value={form.driving_licence_number} onChange={set("driving_licence_number")} />
          </Field>
        </div>
        <div><button className="btn primary" disabled={save.busy}>{save.busy ? "Saving…" : "Save changes"}</button></div>
      </form>
    </>
  );
}

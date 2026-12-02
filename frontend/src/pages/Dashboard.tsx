import { Link } from "react-router";

import { api } from "../api/endpoints";
import { Empty, ErrorBanner, Loading, Money, PageHeader, StatusBadge } from "../components/ui";
import { date, label } from "../format";
import { useAsync } from "../hooks";

export function Dashboard() {
  const data = useAsync(async () => {
    const [me, policies, claims, inbox] = await Promise.all([
      api.me(), api.policies(), api.claims(), api.notifications(),
    ]);
    return { me, policies, claims, inbox };
  }, []);

  if (data.loading) return <Loading />;
  if (!data.data) return <ErrorBanner error={data.error} />;
  const { me, policies, claims, inbox } = data.data;
  const active = policies.filter((p) => p.status === "ACTIVE");
  const open = claims.filter((c) => c.status === "SUBMITTED" || c.status === "IN_REVIEW");

  return (
    <>
      <PageHeader
        title={`Hello, ${me.full_name.split(" ")[0]}`}
        subtitle="Your policies and claims at a glance."
        actions={
          <>
            <Link className="btn" to="/policies/new">Buy a policy</Link>
            <Link className="btn primary" to="/claims/new">File a claim</Link>
          </>
        }
      />
      <div className="grid cols-3">
        <Link to="/policies" className="card stat" style={{ color: "inherit", textDecoration: "none" }}>
          <span className="value">{active.length}</span>
          <span className="label">Active {active.length === 1 ? "policy" : "policies"}</span>
        </Link>
        <Link to="/claims" className="card stat" style={{ color: "inherit", textDecoration: "none" }}>
          <span className="value">{open.length}</span>
          <span className="label">Open {open.length === 1 ? "claim" : "claims"}</span>
        </Link>
        <Link to="/notifications" className="card stat" style={{ color: "inherit", textDecoration: "none" }}>
          <span className="value">{inbox.unread_count}</span>
          <span className="label">Unread notifications</span>
        </Link>
      </div>

      <div className="grid cols-2" style={{ marginTop: 16 }}>
        <section className="card">
          <div className="spread"><h2>Policies</h2><Link to="/policies">View all</Link></div>
          {policies.length === 0 ? (
            <Empty title="No policies yet"><Link to="/policies/new">Get a quote in a minute</Link></Empty>
          ) : (
            policies.slice(0, 4).map((p) => (
              <Link key={p.id} to={`/policies/${p.id}`} className="notification" style={{ color: "inherit" }}>
                <div style={{ flex: 1 }}>
                  <div className="spread"><strong>{p.vehicle.make} {p.vehicle.model}</strong><StatusBadge value={p.status} /></div>
                  <div className="small muted">{p.policy_number} · {p.vehicle.registration_number} · until {date(p.end_date)}</div>
                </div>
              </Link>
            ))
          )}
        </section>
        <section className="card">
          <div className="spread"><h2>Recent claims</h2><Link to="/claims">View all</Link></div>
          {claims.length === 0 ? (
            <Empty title="No claims">We hope it stays that way.</Empty>
          ) : (
            claims.slice(0, 4).map((c) => (
              <Link key={c.id} to={`/claims/${c.id}`} className="notification" style={{ color: "inherit" }}>
                <div style={{ flex: 1 }}>
                  <div className="spread"><strong>{c.claim_number}</strong><StatusBadge value={c.status} /></div>
                  <div className="small muted">{label(c.claim_type)} · <Money value={c.claimed_amount} /> · {date(c.incident_date)}</div>
                </div>
              </Link>
            ))
          )}
        </section>
      </div>
    </>
  );
}

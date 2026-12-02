import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../api/endpoints";
import type { PolicyStatus } from "../api/types";
import { Empty, ErrorBanner, Loading, Money, PageHeader, StatusBadge } from "../components/ui";
import { date, label } from "../format";
import { useAsync } from "../hooks";

const FILTERS: (PolicyStatus | undefined)[] = [undefined, "ACTIVE", "EXPIRED", "CANCELLED"];

export function Policies() {
  const navigate = useNavigate();
  const [status, setStatus] = useState<PolicyStatus | undefined>();
  const policies = useAsync(() => api.policies(status), [status]);

  return (
    <>
      <PageHeader title="Policies" subtitle="Motor policies you hold with us."
                  actions={<Link className="btn primary" to="/policies/new">Buy a policy</Link>} />
      <div className="tabs" role="tablist">
        {FILTERS.map((f) => (
          <button key={f ?? "all"} role="tab" aria-selected={status === f}
                  className={`tab${status === f ? " active" : ""}`} onClick={() => setStatus(f)}>
            {f ? label(f) : "All"}
          </button>
        ))}
      </div>
      <ErrorBanner error={policies.error} />
      {policies.loading ? <Loading /> : !policies.data?.length ? (
        <div className="card"><Empty title="No policies here"><Link to="/policies/new">Get a quote</Link></Empty></div>
      ) : (
        <div className="card table-wrap" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th>Policy</th><th>Vehicle</th><th>Cover</th><th>Valid until</th><th className="num">Premium</th><th>Status</th></tr>
            </thead>
            <tbody>
              {policies.data.map((p) => (
                <tr key={p.id} className="clickable" onClick={() => navigate(`/policies/${p.id}`)}>
                  <td><Link to={`/policies/${p.id}`} className="mono">{p.policy_number}</Link></td>
                  <td>{p.vehicle.make} {p.vehicle.model}<div className="small muted">{p.vehicle.registration_number}</div></td>
                  <td>{label(p.coverage_type)}</td>
                  <td>{date(p.end_date)}</td>
                  <td className="num"><Money value={p.premium.total_premium} /></td>
                  <td><StatusBadge value={p.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

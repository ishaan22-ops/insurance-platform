import { Link, useNavigate } from "react-router";

import { api } from "../api/endpoints";
import { Empty, ErrorBanner, Loading, Money, PageHeader, StatusBadge } from "../components/ui";
import { date, label } from "../format";
import { useAsync } from "../hooks";

export function Claims() {
  const navigate = useNavigate();
  const claims = useAsync(() => api.claims(), []);

  return (
    <>
      <PageHeader title="Claims" subtitle="Track every claim from submission to settlement."
                  actions={<Link className="btn primary" to="/claims/new">File a claim</Link>} />
      <ErrorBanner error={claims.error} />
      {claims.loading ? <Loading /> : !claims.data?.length ? (
        <div className="card"><Empty title="No claims yet">If something happens to your vehicle, file a claim here.</Empty></div>
      ) : (
        <div className="card table-wrap" style={{ padding: 0 }}>
          <table>
            <thead><tr><th>Claim</th><th>Type</th><th>Incident</th><th className="num">Amount</th><th>Status</th></tr></thead>
            <tbody>
              {claims.data.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => navigate(`/claims/${c.id}`)}>
                  <td><Link to={`/claims/${c.id}`} className="mono">{c.claim_number}</Link>
                    <div className="small muted">{c.vehicle_registration_number}</div></td>
                  <td>{label(c.claim_type)}</td>
                  <td>{date(c.incident_date)}</td>
                  <td className="num"><Money value={c.approved_amount ?? c.claimed_amount} /></td>
                  <td><StatusBadge value={c.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

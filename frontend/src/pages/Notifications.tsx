import { useState } from "react";
import { Link } from "react-router";

import { api } from "../api/endpoints";
import type { Notification } from "../api/types";
import { isStaff, useSession } from "../auth";
import { Empty, ErrorBanner, Loading, PageHeader } from "../components/ui";
import { dateTime } from "../format";
import { useAsync, usePolling } from "../hooks";

function linkFor(n: Notification, staff: boolean): string | null {
  if (n.reference_type === "claim") return staff ? `/staff/claims/${n.reference_id}` : `/claims/${n.reference_id}`;
  if (n.reference_type === "policy" && !staff) return `/policies/${n.reference_id}`;
  return null;
}

export function Notifications() {
  const session = useSession();
  const staff = isStaff(session.role);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const inbox = useAsync(() => api.notifications(unreadOnly), [unreadOnly]);
  usePolling(() => void inbox.reload(), true, 5000);

  async function markRead(n: Notification) {
    if (!n.read) {
      await api.markRead(n.id).catch(() => undefined);
      await inbox.reload();
    }
  }

  async function markAll() {
    for (const n of inbox.data?.items ?? []) if (!n.read) await api.markRead(n.id).catch(() => undefined);
    await inbox.reload();
  }

  return (
    <>
      <PageHeader
        title={staff ? "Fraud alerts" : "Notifications"}
        subtitle={staff ? "Claims the fraud rules flagged for mandatory review." : "Updates about your policies and claims."}
        actions={
          <>
            <label className="row small" style={{ gap: 6 }}>
              <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)}
                     style={{ width: "auto" }} /> Unread only
            </label>
            <button className="btn" onClick={markAll} disabled={!inbox.data?.unread_count}>Mark all read</button>
          </>
        }
      />
      <ErrorBanner error={inbox.error} />
      <section className="card">
        {inbox.loading ? <Loading /> : !inbox.data?.items.length ? (
          <Empty title={unreadOnly ? "You're all caught up" : "Nothing here yet"} />
        ) : (
          inbox.data.items.map((n) => {
            const to = linkFor(n, staff);
            return (
              <article key={n.id} className={`notification${n.read ? " read" : ""}`}>
                <span className="dot" aria-hidden />
                <div style={{ flex: 1 }}>
                  <div className="spread">
                    <h3>{to ? <Link to={to} onClick={() => void markRead(n)}>{n.title}</Link> : n.title}</h3>
                    <span className="small muted">{dateTime(n.created_at)}</span>
                  </div>
                  <div className="muted">{n.body}</div>
                  {!n.read && <button className="btn link small" onClick={() => void markRead(n)}>Mark as read</button>}
                </div>
              </article>
            );
          })
        )}
      </section>
    </>
  );
}

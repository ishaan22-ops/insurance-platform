import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";

import { api } from "../api/endpoints";
import { isStaff, useSession, useAuth } from "../auth";

export function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden>
      <path d="M16 2 4 7v8c0 7.5 5.1 13.6 12 15 6.9-1.4 12-7.5 12-15V7z" fill="var(--accent)" />
      <path d="m11 16 3.5 3.5L21.5 12" stroke="#fff" strokeWidth="2.4" fill="none"
            strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function useUnread(): number {
  const [count, setCount] = useState(0);
  const location = useLocation();
  useEffect(() => {
    let alive = true;
    const load = () => api.notifications(true).then((r) => alive && setCount(r.unread_count)).catch(() => {});
    load();
    const id = window.setInterval(load, 10000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [location.pathname]);
  return count;
}

export function Layout() {
  const session = useSession();
  const { logout } = useAuth();
  const unread = useUnread();
  const staff = isStaff(session.role);

  const links = staff
    ? [
        { to: "/staff", label: "Claims queue", end: true },
        { to: "/staff/alerts", label: "Fraud alerts", badge: unread },
      ]
    : [
        { to: "/", label: "Overview", end: true },
        { to: "/policies", label: "Policies" },
        { to: "/claims", label: "Claims" },
        { to: "/notifications", label: "Notifications", badge: unread },
        { to: "/profile", label: "Profile" },
      ];

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <div className="brand">
          <Logo />
          <div>
            MotorCover
            <small>{staff ? "Adjuster workspace" : "Customer portal"}</small>
          </div>
        </div>
        {links.map((link) => (
          <NavLink key={link.to} to={link.to} end={link.end}
                   className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
            {link.label}
            {!!link.badge && <span className="badge accent" aria-label={`${link.badge} unread`}>{link.badge}</span>}
          </NavLink>
        ))}
        <div className="sidebar-footer">
          <div className="who">{session.email}</div>
          <button className="btn link" onClick={() => logout()}>Sign out</button>
        </div>
      </nav>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}

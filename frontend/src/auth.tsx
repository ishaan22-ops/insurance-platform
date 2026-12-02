import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { setToken, setUnauthorizedHandler } from "./api/client";
import { api } from "./api/endpoints";
import type { Role } from "./api/types";

// sessionStorage: survives a page refresh, gone when the tab closes (shorter exposure than
// localStorage for a bearer token). The token is short-lived (30 min) and re-requested on login.
const STORAGE_KEY = "insurance.session";

export interface Session {
  token: string;
  subject: string;
  role: Role;
  email: string;
  expiresAt: number; // epoch ms
}

interface AuthState {
  session: Session | null;
  login: (email: string, password: string) => Promise<Session>;
  logout: (reason?: string) => void;
  notice: string | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function decodeToken(token: string): { sub: string; role: Role; exp: number } {
  const payload = token.split(".")[1] ?? "";
  const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(payload.length / 4) * 4, "="));
  return JSON.parse(json);
}

export function isStaff(role: Role | undefined): boolean {
  return role === "ADJUSTER" || role === "ADMIN";
}

function restore(): Session | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw) as Session;
    return session.expiresAt > Date.now() ? session : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(() => {
    const restored = restore();
    setToken(restored?.token ?? null);
    return restored;
  });
  const [notice, setNotice] = useState<string | null>(null);

  const logout = useCallback((reason?: string) => {
    sessionStorage.removeItem(STORAGE_KEY);
    setToken(null);
    setSession(null);
    setNotice(reason ?? null);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await api.login(email, password);
    const claims = decodeToken(result.access_token);
    const next: Session = {
      token: result.access_token,
      subject: claims.sub,
      role: result.role,
      email: email.trim().toLowerCase(),
      expiresAt: claims.exp * 1000,
    };
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    setToken(next.token);
    setSession(next);
    setNotice(null);
    return next;
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => logout("Your session has ended. Please sign in again."));
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(
      () => logout("Your session expired. Please sign in again."),
      Math.max(0, session.expiresAt - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [session, logout]);

  const value = useMemo(() => ({ session, login, logout, notice }), [session, login, logout, notice]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export function useSession(): Session {
  const { session } = useAuth();
  if (!session) throw new Error("useSession requires a signed-in user");
  return session;
}

/** Route guard: signed in, and (optionally) in one of `roles`. */
export function RequireRole({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { session } = useAuth();
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(session.role)) {
    return <Navigate to={isStaff(session.role) ? "/staff" : "/"} replace />;
  }
  return <>{children}</>;
}

"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { tokenStore } from "@/lib/api";
import { authService } from "@/services/auth.service";

const AuthContext = createContext(null);

export const ROLES = { SUPER_ADMIN: "super_admin", ADMIN: "admin", CUSTOMER: "customer" };
/** Every role except Customer is staff: Super Admin, Admin and custom roles such as "Purchase". */
export const isStaffRole = (role) => !!role && role !== ROLES.CUSTOMER;

export function homeFor(user) {
  return user && isStaffRole(user.role) ? "/admin" : "/account";
}

/** "Once per sign-in" things (the membership popup) are remembered in sessionStorage; forget them on sign-out. */
function forgetPerSignInState() {
  try {
    const ss = window.sessionStorage;
    Object.keys(ss).filter((k) => k.startsWith("membership-popup:")).forEach((k) => ss.removeItem(k));
  } catch {
    /* storage unavailable */
  }
}

// A non-secret "someone signed in on this browser" marker. Without it there is no refresh cookie to try, so guests
// skip the /auth/refresh call (and the 401 it would log) on every page load. The real credential stays httpOnly.
const HINT = "has-session";
const hint = {
  get: () => { try { return window.localStorage.getItem(HINT) === "1"; } catch { return true; } },
  set: (on) => { try { if (on) window.localStorage.setItem(HINT, "1"); else window.localStorage.removeItem(HINT); } catch { /* ignore */ } },
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState("loading"); // loading | authenticated | anonymous

  const applySession = useCallback((data) => {
    tokenStore.set(data.access_token);
    hint.set(true);
    setUser(data.user);
    setStatus("authenticated");
    return data.user;
  }, []);

  const clearSession = useCallback(() => {
    tokenStore.clear();
    hint.set(false);
    setUser(null);
    setStatus("anonymous");
  }, []);

  // Restore the session on first load from the httpOnly refresh cookie.
  useEffect(() => {
    tokenStore.onExpired(clearSession);
    let cancelled = false;
    (hint.get() ? authService.refresh() : Promise.reject(new Error("no session on this browser")))
      .then((data) => !cancelled && applySession(data))
      .catch(() => !cancelled && clearSession());
    return () => {
      cancelled = true;
    };
  }, [applySession, clearSession]);

  const login = useCallback(async (creds) => applySession(await authService.login(creds)), [applySession]);
  const register = useCallback(async (payload) => applySession(await authService.register(payload)), [applySession]);

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      forgetPerSignInState();
      clearSession();
    }
  }, [clearSession]);

  const logoutAll = useCallback(async () => {
    try {
      await authService.logoutAll();
    } finally {
      forgetPerSignInState();
      clearSession();
    }
  }, [clearSession]);

  const changePassword = useCallback(
    async (payload) => applySession(await authService.changePassword(payload)),
    [applySession],
  );

  const value = useMemo(
    () => ({
      user,
      status,
      isAuthenticated: status === "authenticated",
      isStaff: !!user && isStaffRole(user.role),
      isSuperAdmin: user?.role === ROLES.SUPER_ADMIN,
      hasPermission: (code) => user?.role === ROLES.SUPER_ADMIN || !!user?.permissions?.includes(code),
      login,
      register,
      logout,
      logoutAll,
      changePassword,
    }),
    [user, status, login, register, logout, logoutAll, changePassword],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

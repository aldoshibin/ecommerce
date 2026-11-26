"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { homeFor, isStaffRole, useAuth } from "@/context/AuthContext";
import { PageLoader } from "@/components/shared/PageLoader";

/**
 * Client-side route guard for UX only — every API call is authorised again on the server.
 * roles: list of allowed role codes; staff: any staff role (built-in or custom). Wrong role → sent to that user's own home.
 */
export function RequireAuth({ roles, staff = false, children }) {
  const { status, user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const allowed = status === "authenticated" && (staff ? isStaffRole(user.role) : !roles || roles.includes(user.role));

  useEffect(() => {
    if (status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (status === "authenticated" && !allowed) router.replace(homeFor(user));
  }, [status, allowed, user, router, pathname]);

  if (!allowed) return <PageLoader />;
  return children;
}

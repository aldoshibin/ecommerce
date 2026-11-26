"use client";

import { useAuth } from "@/context/AuthContext";

/**
 * Who is looking at store prices: null while the sign-in is still being restored, then "guest" or the user id.
 * Store pages wait for it (so members never see guest prices after a reload) and refetch when it changes.
 */
export function useViewer() {
  const { user, status } = useAuth();
  return status === "loading" ? null : String(user?.id ?? "guest");
}

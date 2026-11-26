"use client";

import Link from "next/link";
import { ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/shared/EmptyState";
import { useAuth } from "@/context/AuthContext";

/**
 * Shows children only if the signed-in staff user holds the permission (UX only; the API enforces it too).
 * `permission` may be an array: all are required, or any one of them with `any`.
 */
export function RequirePermission({ permission, any = false, children }) {
  const { hasPermission } = useAuth();
  const codes = Array.isArray(permission) ? permission : [permission];
  if (any ? codes.some(hasPermission) : codes.every(hasPermission)) return children;
  return (
    <EmptyState
      icon={ShieldAlert}
      title="You don't have access to this page"
      description="Ask a Super Admin to grant your role this permission."
      action={
        <Button asChild variant="outline">
          <Link href="/admin">Back to dashboard</Link>
        </Button>
      }
    />
  );
}

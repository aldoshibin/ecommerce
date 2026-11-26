"use client";

import { useCallback } from "react";
import { useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { categoryService } from "@/services/catalog.service";
import { planAdminService } from "@/services/membership.service";

/** Category tree and (if this staff member manages memberships) the plan list for the voucher form. */
export function useCouponOptions() {
  const { hasPermission } = useAuth();
  const canPlans = hasPermission("memberships.manage");
  const { data: tree } = useApiQuery(categoryService.tree);
  const planFetcher = useCallback(() => (canPlans ? planAdminService.list() : Promise.resolve(null)), [canPlans]);
  const { data: plans, loading } = useApiQuery(planFetcher);
  return { tree, plans, ready: !!tree && !loading };
}

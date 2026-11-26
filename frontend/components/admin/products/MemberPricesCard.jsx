"use client";

import { useCallback } from "react";
import Link from "next/link";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { planAdminService } from "@/services/membership.service";

const SOURCE = { product: "Product rule", subcategory: "Subcategory rule", category: "Category rule", plan: "Plan default" };

/** What each plan's members pay for this product, worked out by the API from the plan's rules. */
export function MemberPricesCard({ productId, version, canManagePlans }) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fetcher = useCallback(() => planAdminService.productPrices(productId), [productId, version]);
  const { data, error } = useApiQuery(fetcher);
  if (error) return null;
  const noPlans = data && data.variants.every((v) => !v.plans.length);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Member prices</CardTitle>
        <CardDescription>
          What members of each active plan pay per unit, including GST. Change them in {canManagePlans ? <Link className="underline" href="/admin/memberships">membership plans</Link> : "membership plans"}.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        {!data ? <div className="px-6"><Skeleton className="h-24" /></div>
          : noPlans ? <p className="px-6 text-sm text-muted-foreground">No active membership plans.</p>
          : (
            <Table aria-label="Member prices">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-6">SKU</TableHead>
                  <TableHead>Plan</TableHead>
                  <TableHead>Rule</TableHead>
                  <TableHead>Member sale value</TableHead>
                  <TableHead>Pays (incl. GST)</TableHead>
                  <TableHead className="pr-6">Saves</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.variants.flatMap((v) => v.plans.map((p, i) => (
                  <TableRow key={`${v.variant_id}-${p.plan_id}`}>
                    <TableCell className="pl-6 font-mono text-xs">{i === 0 ? v.sku : ""}</TableCell>
                    <TableCell>{p.plan_name} {p.plan_status !== "active" && <StatusBadge className="ml-1">Inactive</StatusBadge>}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{p.rule_source ? SOURCE[p.rule_source] : "None"}</TableCell>
                    <TableCell className="tabular">{formatMoney(p.member_sale_value)}</TableCell>
                    <TableCell className="tabular font-medium">{formatMoney(p.customer_pays)}</TableCell>
                    <TableCell className="pr-6 tabular text-[oklch(0.42_0.12_155)]">{Number(p.member_saving) > 0 ? formatMoney(p.member_saving) : "—"}</TableCell>
                  </TableRow>
                )))}
              </TableBody>
            </Table>
          )}
      </CardContent>
    </Card>
  );
}

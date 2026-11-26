"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Crown, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { discountLabel, planAdminService } from "@/services/membership.service";

function PlansPage() {
  const router = useRouter();
  const { data: plans, error } = useApiQuery(planAdminService.list);
  const add = <Button asChild><Link href="/admin/memberships/plans/new"><Plus /> New plan</Link></Button>;

  return (
    <>
      <PageHeader title="Membership plans" description="Fees, member discounts and the category and product rules behind member prices." actions={add} />
      {error ? <EmptyState title="Couldn't load plans" description={error} />
        : !plans ? <Skeleton className="h-64" />
        : !plans.length ? <EmptyState icon={Crown} title="No plans yet" description="Create your first plan, e.g. Silver, Gold and Platinum." action={add} />
        : (
          <div className="rounded-xl border bg-card shadow-xs">
            <Table aria-label="Membership plans">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-4">Plan</TableHead>
                  <TableHead>Fee</TableHead>
                  <TableHead>Duration</TableHead>
                  <TableHead>Default discount</TableHead>
                  <TableHead>Rules</TableHead>
                  <TableHead>Members</TableHead>
                  <TableHead>Fees collected</TableHead>
                  <TableHead className="pr-4">Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plans.map((p) => (
                  <TableRow key={p.id} className="cursor-pointer" onClick={() => router.push(`/admin/memberships/plans/${p.id}`)}>
                    <TableCell className="pl-4">
                      <Link href={`/admin/memberships/plans/${p.id}`} className="flex items-center gap-2 font-medium" onClick={(e) => e.stopPropagation()}>
                        <span className="size-2.5 rounded-full" style={{ background: p.badge_color || "var(--primary)" }} aria-hidden />
                        {p.name}
                      </Link>
                      <span className="font-mono text-xs text-muted-foreground">{p.code} · rank {p.rank}</span>
                    </TableCell>
                    <TableCell className="tabular">{formatMoney(p.fee)}</TableCell>
                    <TableCell>{p.duration_days} days</TableCell>
                    <TableCell>{discountLabel(p.discount_type, p.discount_value)}</TableCell>
                    <TableCell className="text-sm text-muted-foreground">{p.category_rule_count} category · {p.product_rule_count} product</TableCell>
                    <TableCell className="tabular">
                      {p.stats.active_members}
                      {p.stats.pending_requests > 0 && <StatusBadge tone="warning" className="ml-2">{p.stats.pending_requests} awaiting payment</StatusBadge>}
                    </TableCell>
                    <TableCell className="tabular">{formatMoney(p.stats.revenue)}</TableCell>
                    <TableCell className="pr-4"><StatusBadge tone={p.status === "active" ? "success" : "muted"}>{p.status === "active" ? "Active" : "Inactive"}</StatusBadge></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="memberships.manage">
      <PlansPage />
    </RequirePermission>
  );
}

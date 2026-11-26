"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { CouponForm } from "@/components/admin/coupons/CouponForm";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { COUPON_STATUS, couponAdminService } from "@/services/pricing.service";
import { useCouponOptions } from "../useCouponOptions";

function EditCoupon() {
  const { id } = useParams();
  const router = useRouter();
  const fetcher = useCallback(() => couponAdminService.get(id), [id]);
  const { data, error } = useApiQuery(fetcher);
  const { tree, plans, ready } = useCouponOptions();
  const [latest, setLatest] = useState(null);
  const [revision, setRevision] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const c = latest ?? data;

  if (error) return <EmptyState title="Voucher not found" description={error} action={<Button asChild variant="outline"><Link href="/admin/coupons"><ArrowLeft /> All vouchers</Link></Button>} />;
  if (!c || !ready) return <Skeleton className="h-[600px]" />;
  const st = COUPON_STATUS[c.status];

  return (
    <>
      <PageHeader title={<span className="flex items-center gap-3 font-mono">{c.code} <StatusBadge tone={st.tone}>{st.label}</StatusBadge></span>}
        description={`${c.summary} · used ${c.used_count}${c.usage_limit_total ? ` of ${c.usage_limit_total}` : ""} times · ${formatMoney(c.stats.discount_given)} given`}
        actions={<Button asChild variant="outline"><Link href="/admin/coupons"><ArrowLeft /> All vouchers</Link></Button>} />
      <div className="grid gap-6">
        <CouponForm key={revision} coupon={c} tree={tree} plans={plans} onSaved={(x) => { setLatest(x); setRevision((r) => r + 1); }} />
        <Card>
          <CardHeader>
            <CardTitle>Recent use</CardTitle>
            <CardDescription>Uses are recorded when an order is placed with the voucher.</CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            {c.recent_usage.length === 0 ? <p className="px-6 text-sm text-muted-foreground">Not used yet.</p> : (
              <Table aria-label="Voucher usage">
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-6">Customer</TableHead><TableHead>Order</TableHead><TableHead>Discount</TableHead><TableHead className="pr-6">When</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {c.recent_usage.map((u) => (
                    <TableRow key={u.id} className={u.reversed ? "text-muted-foreground line-through" : ""}>
                      <TableCell className="pl-6">{u.customer.name} <span className="text-xs text-muted-foreground">{u.customer.email}</span></TableCell>
                      <TableCell className="font-mono text-xs">{u.order_number ?? "—"}</TableCell>
                      <TableCell className="tabular">{formatMoney(u.discount_amount)}</TableCell>
                      <TableCell className="pr-6 text-sm">{formatDateTime(u.used_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
      <div className="mt-10 flex items-center justify-between rounded-xl border border-destructive/30 p-4">
        <div>
          <p className="font-medium">Delete voucher</p>
          <p className="text-sm text-muted-foreground">It stops working immediately. Past orders keep their record and the code stays reserved.</p>
        </div>
        <Button variant="outline" className="text-destructive" onClick={() => setConfirm(true)}><Trash2 /> Delete</Button>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} destructive title={`Delete ${c.code}?`} confirmLabel="Delete voucher"
        onConfirm={async () => {
          try { await couponAdminService.remove(c.id); toast.success("Voucher deleted"); router.replace("/admin/coupons"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="coupons.manage">
      <EditCoupon />
    </RequirePermission>
  );
}

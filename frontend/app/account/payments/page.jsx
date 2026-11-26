"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, CreditCard } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { PAY_METHOD, orderService } from "@/services/order.service";

export default function MyPaymentsPage() {
  const [page, setPage] = useState(1);
  const fetcher = useCallback(() => orderService.payments({ page, page_size: 20 }), [page]);
  const { data, error } = useApiQuery(fetcher);
  return (
    <>
      <PageHeader title="Payments" description="Every payment you've made for orders and memberships, with refunds." />
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : !data ? <Skeleton className="h-64 rounded-xl" /> : data.items.length === 0 ? (
        <EmptyState icon={CreditCard} title="No payments yet" description="Payments appear here once you pay for an order or membership." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="Payment history">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Date</TableHead><TableHead>For</TableHead><TableHead>Method</TableHead>
                <TableHead>Status</TableHead><TableHead className="pr-4 text-right">Amount</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="pl-4 text-sm whitespace-nowrap">{formatDateTime(p.at)}</TableCell>
                  <TableCell>
                    {p.kind === "order" ? <Link href={`/account/orders/${p.order_id}`} className="font-mono text-sm text-primary hover:underline">{p.for}</Link>
                      : <span className="text-sm">Membership <span className="font-mono">{p.for}</span></span>}
                    {p.reference && <span className="block font-mono text-[11px] text-muted-foreground">{p.reference}</span>}
                  </TableCell>
                  <TableCell className="text-sm">{p.gateway === "cod" ? "Cash on delivery" : PAY_METHOD[p.method] ?? "Online"}</TableCell>
                  <TableCell>
                    <StatusBadge tone={p.status === "captured" ? "success" : "danger"}>{p.status === "captured" ? "Paid" : "Failed"}</StatusBadge>
                    {p.failure_reason && <span className="block max-w-56 text-xs text-muted-foreground">{p.failure_reason}</span>}
                    {p.refunds.map((r, i) => <span key={i} className="block text-xs text-muted-foreground">{formatMoney(r.amount)} refunded</span>)}
                  </TableCell>
                  <TableCell className="pr-4 text-right font-medium tabular">{formatMoney(p.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {data.pages > 1 && (
            <div className="flex items-center justify-end gap-2 border-t p-3 text-sm">
              <span className="text-muted-foreground">Page {data.page} of {data.pages}</span>
              <Button size="icon" variant="outline" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              <Button size="icon" variant="outline" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </div>
          )}
        </div>
      )}
    </>
  );
}

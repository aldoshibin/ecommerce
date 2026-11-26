"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, Package } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { OrderStatusBadge, PaymentStatusBadge } from "@/components/orders/OrderBits";
import { OrderStats } from "@/components/orders/OrderStats";
import { EmptyState } from "@/components/shared/EmptyState";
import { ProductImage } from "@/components/store/ProductCard";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { orderService } from "@/services/order.service";

const TABS = [
  { value: "", label: "All" },
  { value: "active", label: "In progress" },
  { value: "delivered", label: "Delivered" },
  { value: "cancelled", label: "Cancelled" },
];

export default function MyOrdersPage() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const fetcher = useCallback(() => orderService.list({ page, page_size: 10, ...(status ? { status } : {}) }), [page, status]);
  const { data, error } = useApiQuery(fetcher);

  return (
    <>
      <PageHeader title="My orders" description="Track orders, pay for pending ones and see what you've saved." />
      <OrderStats />
      <div className="mt-8 mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Filter orders">
        {TABS.map((t) => (
          <Button key={t.value} role="tab" aria-selected={status === t.value} size="sm" variant={status === t.value ? "default" : "outline"} className="rounded-full"
            onClick={() => { setStatus(t.value); setPage(1); }}>{t.label}</Button>
        ))}
      </div>
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : !data ? (
        <div className="grid gap-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      ) : data.items.length === 0 ? (
        <EmptyState icon={Package} title={status ? "No orders here" : "No orders yet"} description="Orders you place will show up here."
          action={<Button asChild><Link href="/shop">Start shopping</Link></Button>} />
      ) : (
        <>
          <ul className="grid gap-3" data-testid="orders-list">
            {data.items.map((o) => (
              <li key={o.id}>
                <Link href={`/account/orders/${o.id}`} className="grid gap-3 rounded-2xl border bg-card p-4 transition-shadow hover:shadow-md sm:grid-cols-[1fr_auto] sm:items-center">
                  <div className="grid gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-semibold">{o.order_number}</span>
                      <OrderStatusBadge status={o.status} />
                      <PaymentStatusBadge status={o.payment_status} />
                    </div>
                    <p className="text-xs text-muted-foreground">Placed {formatDate(o.placed_at)} · {o.items_count} item{o.items_count === 1 ? "" : "s"} · {o.shipping_method === "pickup" ? "Store pickup" : "Home delivery"}</p>
                    <div className="flex gap-1.5">
                      {o.preview.map((p, i) => (
                        <span key={i} className="size-11 rounded-lg border bg-white p-0.5" title={p.name}><ProductImage image={p.image_url ? { thumb_url: p.image_url } : null} alt={p.name} className="size-full" /></span>
                      ))}
                    </div>
                  </div>
                  <div className="sm:text-right">
                    <p className="text-lg font-semibold tabular">{formatMoney(o.grand_total)}</p>
                    {o.payment_due_by && <p className="text-xs font-medium text-[oklch(0.5_0.12_60)]">Pay by {formatDateTime(o.payment_due_by)}</p>}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
          {data.pages > 1 && (
            <div className="mt-4 flex items-center justify-end gap-2 text-sm">
              <span className="text-muted-foreground">Page {data.page} of {data.pages}</span>
              <Button size="icon" variant="outline" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              <Button size="icon" variant="outline" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </div>
          )}
        </>
      )}
    </>
  );
}

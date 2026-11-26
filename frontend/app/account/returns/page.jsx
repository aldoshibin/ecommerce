"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ReturnStatusBadge } from "@/components/orders/FulfilmentBits";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { ProductImage } from "@/components/store/ProductCard";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { accountDocsService } from "@/services/fulfilment.service";

const NEXT_STEP = {
  requested: "We're reviewing your request.",
  approved: "Approved. Pack the items; our delivery partner will collect them (or drop them at the store).",
  received: "We've received the items. Your refund is on its way.",
  refunded: "Refunded to your original payment method (or as agreed for cash on delivery).",
  rejected: "Not accepted.",
  cancelled: "You cancelled this request.",
};

export default function MyReturnsPage() {
  const [page, setPage] = useState(1);
  const [cancel, setCancel] = useState(null);
  const fetcher = useCallback(() => accountDocsService.returns({ page, page_size: 10 }), [page]);
  const { data, error, reload } = useApiQuery(fetcher);
  return (
    <>
      <PageHeader title="Returns & refunds" description="Start a return from a delivered order; track it here." />
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : !data ? <Skeleton className="h-64 rounded-xl" /> : data.items.length === 0 ? (
        <EmptyState icon={RotateCcw} title="No returns" description="To return something, open a delivered order and choose “Return items”."
          action={<Button asChild variant="outline"><Link href="/account/orders?status=delivered">Delivered orders</Link></Button>} />
      ) : (
        <ul className="grid gap-3" data-testid="returns-list">
          {data.items.map((r) => (
            <li key={r.id} className="grid gap-3 rounded-2xl border bg-card p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-semibold">{r.number}</span>
                  <ReturnStatusBadge status={r.status} />
                  <span className="text-xs text-muted-foreground">for <Link href={`/account/orders/${r.order.id}`} className="font-mono text-primary hover:underline">{r.order.order_number}</Link> · {formatDate(r.requested_at)}</span>
                </div>
                <p className="text-sm">Refund <span className="font-semibold tabular">{formatMoney(r.refund_amount)}</span>{r.includes_shipping && <span className="text-xs text-muted-foreground"> incl. delivery</span>}</p>
              </div>
              <ul className="flex flex-wrap gap-3">
                {r.items.map((i) => (
                  <li key={i.id} className="flex items-center gap-2 text-sm">
                    <span className="size-9 rounded-md border bg-white p-0.5"><ProductImage image={i.image_url ? { thumb_url: i.image_url } : null} alt="" className="size-full" /></span>
                    {i.quantity} × {i.name}
                  </li>
                ))}
              </ul>
              <p className="text-sm text-muted-foreground">{r.reason_label}{r.comments ? ` — “${r.comments}”` : ""}</p>
              <p className="text-sm">{NEXT_STEP[r.status]}{r.reject_reason ? ` ${r.reject_reason}` : ""}</p>
              {r.can_cancel && <Button size="sm" variant="outline" className="justify-self-start" onClick={() => setCancel(r)}>Cancel request</Button>}
            </li>
          ))}
        </ul>
      )}
      {data?.pages > 1 && (
        <div className="mt-4 flex items-center justify-end gap-2 text-sm">
          <span className="text-muted-foreground">Page {data.page} of {data.pages}</span>
          <Button size="icon" variant="outline" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
          <Button size="icon" variant="outline" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
        </div>
      )}
      <ConfirmDialog open={!!cancel} onOpenChange={(o) => !o && setCancel(null)} title="Cancel this return request?" confirmLabel="Cancel request" destructive
        description="You can request a new return while the return window is open."
        onConfirm={async () => {
          try { await accountDocsService.cancelReturn(cancel.id); toast.success("Return request cancelled"); reload(); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

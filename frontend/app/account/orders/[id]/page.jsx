"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Clock, CreditCard, Loader2, RotateCcw, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CancelDialog } from "@/components/orders/CancelDialog";
import { AddressBlock, OrderHistory, OrderItems, OrderStatusBadge, OrderTotals, OrderTracker, PaymentStatusBadge, PaymentsList } from "@/components/orders/OrderBits";
import { DocumentsList, ReturnsSummary, ShipmentDetails } from "@/components/orders/FulfilmentBits";
import { ReturnRequestDialog } from "@/components/orders/ReturnRequestDialog";
import { usePayment } from "@/components/payments/usePayment";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { accountDocsService } from "@/services/fulfilment.service";
import { orderService } from "@/services/order.service";

export default function MyOrderPage() {
  const { id } = useParams();
  const fetcher = useCallback(() => orderService.get(id), [id]);
  const { data: o, error, reload } = useApiQuery(fetcher);
  const { pay, dialog } = usePayment();
  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [returning, setReturning] = useState(false);

  if (error) return <EmptyState title="Order not found" description={error} action={<Button asChild variant="outline"><Link href="/account/orders">Back to my orders</Link></Button>} />;
  if (!o) return <Skeleton className="h-96 rounded-2xl" />;

  const payNow = async () => {
    setPaying(true);
    try {
      const result = await pay(await orderService.pay(o.id));
      if (result.status === "paid") toast.success("Payment received. Your order is confirmed!");
      else if (result.status === "failed") toast.error(`Payment failed: ${result.message}`);
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setPaying(false);
      reload();
    }
  };

  return (
    <>
      <Link href="/account/orders" className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> My orders</Link>
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight">
            <span className="font-mono">{o.order_number}</span> <OrderStatusBadge status={o.status} /> <PaymentStatusBadge status={o.payment_status} />
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">Placed {formatDateTime(o.placed_at)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {o.can_pay && <Button onClick={payNow} disabled={paying} data-testid="pay-now">{paying ? <Loader2 className="animate-spin" /> : <CreditCard />} Pay {formatMoney(o.grand_total)}</Button>}
          {o.can_cancel && <Button variant="outline" onClick={() => setCancelling(true)} data-testid="cancel-order"><XCircle /> Cancel order</Button>}
          {o.can_return && <Button variant="outline" onClick={() => setReturning(true)} data-testid="return-items"><RotateCcw /> Return items</Button>}
        </div>
      </div>

      {o.status === "pending" && o.payment_due_by && (
        <p className="mb-6 flex items-center gap-2 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm" role="status">
          <Clock className="size-4 shrink-0" /> Complete the payment by {formatDateTime(o.payment_due_by)} or the order will be cancelled automatically.
          {o.payment_status === "failed" && " Your last attempt didn't go through — you can try again."}
        </p>
      )}
      {o.status === "cancelled" && (
        <p className="mb-6 rounded-xl border bg-muted/50 px-4 py-3 text-sm" role="status">
          Cancelled {formatDateTime(o.cancelled_at)}{o.cancel_reason ? ` — ${o.cancel_reason}` : ""}.
          {Number(o.amount_refunded) > 0 && ` ${formatMoney(o.amount_refunded)} has been refunded to your original payment method.`}
        </p>
      )}

      <div className="grid gap-6">
        {o.status !== "pending" && o.status !== "cancelled" && <Card><CardContent className="pt-6"><OrderTracker order={o} /></CardContent></Card>}
        {o.shipment && <Card><CardHeader><CardTitle className="text-base">Delivery</CardTitle></CardHeader><CardContent><ShipmentDetails shipment={o.shipment} deliveryDays={o.delivery_days} /></CardContent></Card>}
        {o.returns.length > 0 && <Card><CardHeader><CardTitle className="text-base">Returns</CardTitle></CardHeader><CardContent><ReturnsSummary returns={o.returns} linkFor={() => "/account/returns"} /></CardContent></Card>}
        <OrderItems order={o} />
        <div className="grid gap-6 lg:grid-cols-3">
          <Card><CardHeader><CardTitle className="text-base">{o.shipping_method === "pickup" ? "Collection" : "Delivery address"}</CardTitle></CardHeader>
            <CardContent><AddressBlock order={o} />{o.customer_note && <p className="mt-3 text-sm text-muted-foreground">Note: {o.customer_note}</p>}</CardContent></Card>
          <Card><CardHeader><CardTitle className="text-base">Payment</CardTitle></CardHeader>
            <CardContent className="grid gap-3"><p className="text-sm">{o.payment_method === "cod" ? "Cash on delivery" : "Online payment"}</p><PaymentsList order={o} /></CardContent></Card>
          <Card><CardHeader><CardTitle className="text-base">Summary</CardTitle></CardHeader><CardContent><OrderTotals order={o} /></CardContent></Card>
        </div>
        {(o.status !== "pending" && o.status !== "cancelled") || o.documents.length > 0 ? (
          <Card><CardHeader><CardTitle className="text-base">Invoice</CardTitle></CardHeader>
            <CardContent><DocumentsList documents={o.documents} onDownload={(d) => accountDocsService.download(d.id, d.number)} /></CardContent></Card>
        ) : null}
        <Card><CardHeader><CardTitle className="text-base">History</CardTitle></CardHeader><CardContent><OrderHistory history={o.history} /></CardContent></Card>
      </div>

      <CancelDialog open={cancelling} onOpenChange={setCancelling}
        description={o.payment_status === "paid" ? "The amount you paid is refunded to your original payment method." : "Nothing will be charged."}
        onConfirm={async (reason) => { await orderService.cancel(o.id, reason); toast.success("Order cancelled"); reload(); }} />
      {returning && <ReturnRequestDialog orderId={o.id} open={returning} onOpenChange={setReturning} onDone={() => reload()} />}
      {dialog}
    </>
  );
}

"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertTriangle, ArrowLeft, ArrowRight, FileText, Loader2, Undo2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ShippingPanel } from "@/components/admin/orders/ShippingPanel";
import { CancelDialog } from "@/components/orders/CancelDialog";
import { DocumentsList, ReturnsSummary } from "@/components/orders/FulfilmentBits";
import { AddressBlock, OrderHistory, OrderItems, OrderStatusBadge, OrderTotals, PaymentStatusBadge, PaymentsList } from "@/components/orders/OrderBits";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { fulfilmentAdminService } from "@/services/fulfilment.service";
import { orderAdminService } from "@/services/order.service";

function RefundDialog({ order, open, onOpenChange, onDone }) {
  const online = order.payment_method === "online";
  const [amount, setAmount] = useState(order.refundable);
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState("upi");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState({});
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      const o = await orderAdminService.refund(order.id, { amount, reason: reason.trim(), ...(online ? {} : { method, reference: reference.trim() || null }) });
      toast.success(`${formatMoney(amount)} refunded`);
      onOpenChange(false);
      onDone(o);
    } catch (err) {
      const list = err?.response?.data?.errors;
      if (list?.length) setErrors(Object.fromEntries(list.map((x) => [x.field, x.message])));
      else toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Refund {order.order_number}</DialogTitle>
          <DialogDescription>
            {online ? "The money goes back to the customer's original payment method through the gateway."
              : "Record money you've paid back to the customer for this cash-on-delivery order."} Up to {formatMoney(order.refundable)}.
          </DialogDescription>
        </DialogHeader>
        <form id="refund-form" onSubmit={submit} className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="refund-amount">Amount (₹)</Label>
            <Input id="refund-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={!!errors.amount} />
            {errors.amount && <p className="text-sm text-destructive">{errors.amount}</p>}
          </div>
          {!online && (
            <div className="grid grid-cols-2 gap-3">
              <div className="grid gap-1.5">
                <Label htmlFor="refund-method">Paid back by</Label>
                <select id="refund-method" value={method} onChange={(e) => setMethod(e.target.value)} className="h-9 rounded-md border bg-card px-3 text-sm">
                  <option value="upi">UPI</option><option value="bank_transfer">Bank transfer</option><option value="cash">Cash</option>
                </select>
                {errors.method && <p className="text-sm text-destructive">{errors.method}</p>}
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="refund-ref">Reference</Label>
                <Input id="refund-ref" value={reference} onChange={(e) => setReference(e.target.value)} disabled={method === "cash"} aria-invalid={!!errors.reference} />
                {errors.reference && <p className="text-sm text-destructive">{errors.reference}</p>}
              </div>
            </div>
          )}
          <div className="grid gap-1.5">
            <Label htmlFor="refund-reason">Reason</Label>
            <Textarea id="refund-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} required minLength={3} maxLength={255} />
            {errors.reason && <p className="text-sm text-destructive">{errors.reason}</p>}
          </div>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>Close</Button>
          <Button type="submit" form="refund-form" disabled={busy || reason.trim().length < 3}>{busy && <Loader2 className="animate-spin" />} Refund</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function OrderDetail() {
  const { id } = useParams();
  const { hasPermission } = useAuth();
  const fetcher = useCallback(() => orderAdminService.get(id), [id]);
  const { data, error, reload } = useApiQuery(fetcher);
  const [fresh, setFresh] = useState(null);
  const o = fresh && String(fresh.id) === String(id) ? fresh : data;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(null);
  const [cancelling, setCancelling] = useState(false);
  const [refunding, setRefunding] = useState(false);

  if (error) return <EmptyState title="Order not found" description={error} />;
  if (!o) return <Skeleton className="h-96 rounded-2xl" />;

  const move = async (status) => {
    setBusy(status);
    try {
      setFresh(await orderAdminService.setStatus(o.id, status, note.trim()));
      setNote("");
      toast.success("Status updated");
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const canRefund = hasPermission("payments.manage") && Number(o.refundable) > 0;

  return (
    <>
      <Link href="/admin/orders" className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Orders</Link>
      <div className="mb-6 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight">
            <span className="font-mono">{o.order_number}</span> <OrderStatusBadge status={o.status} /> <PaymentStatusBadge status={o.payment_status} />
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Placed {formatDateTime(o.placed_at)} · {o.payment_method === "cod" ? "Cash on delivery" : "Online payment"} · {o.shipping_method === "pickup" ? "Store pickup" : "Home delivery"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canRefund && <Button variant="outline" onClick={() => setRefunding(true)} data-testid="refund-order"><Undo2 /> Refund</Button>}
          {o.can_cancel && <Button variant="outline" className="text-destructive" onClick={() => setCancelling(true)} data-testid="admin-cancel"><XCircle /> Cancel order</Button>}
        </div>
      </div>

      {o.needs_attention && (
        <div className="mb-6 flex flex-wrap items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm" role="alert">
          <AlertTriangle className="size-5 shrink-0 text-destructive" /> <span className="flex-1">{o.needs_attention}</span>
          {hasPermission("payments.manage") && (
            <Button size="sm" variant="ghost" onClick={async () => { try { setFresh(await orderAdminService.clearAttention(o.id)); } catch (e) { toast.error(apiErrorMessage(e)); } }}>Mark resolved</Button>
          )}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid min-w-0 content-start gap-6">
          {o.next_statuses.length > 0 && (
            <Card>
              <CardHeader><CardTitle className="text-base">Update status</CardTitle></CardHeader>
              <CardContent className="grid gap-3">
                <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={255} placeholder="Note (optional), e.g. courier & tracking number" aria-label="Status note" />
                <div className="flex flex-wrap gap-2">
                  {o.next_statuses.map((s) => (
                    <Button key={s.code} onClick={() => move(s.code)} disabled={!!busy} data-testid={`to-${s.code}`}>
                      {busy === s.code ? <Loader2 className="animate-spin" /> : <ArrowRight />} {s.code === "delivered" && o.shipping_method === "pickup" ? "Collected" : s.label}
                    </Button>
                  ))}
                </div>
                {o.payment_method === "cod" && o.payment_status === "cod_pending" && o.next_statuses.some((s) => s.code === "delivered") && (
                  <p className="text-xs text-muted-foreground">Marking delivered records {formatMoney(o.grand_total)} cash collected.</p>
                )}
              </CardContent>
            </Card>
          )}
          {o.status === "pending" && <p className="rounded-xl border bg-muted/40 p-4 text-sm">Waiting for the customer&apos;s online payment (until {formatDateTime(o.payment_due_by)}). It is confirmed automatically when the gateway reports the payment.</p>}
          {(o.can_ship || o.shipment) && o.shipping_method === "delivery" && (
            <Card><CardHeader><CardTitle className="text-base">{o.shipment ? "Shipment" : "Ship this order"}</CardTitle></CardHeader>
              <CardContent><ShippingPanel order={o} onUpdated={setFresh} /></CardContent></Card>
          )}
          <OrderItems order={o} showCost={"cost_of_goods" in o} />
          {o.returns.length > 0 && (
            <Card><CardHeader><CardTitle className="text-base">Returns</CardTitle></CardHeader>
              <CardContent><ReturnsSummary returns={o.returns} linkFor={(r) => `/admin/returns/${r.id}`} /></CardContent></Card>
          )}
          <div className="grid gap-6 md:grid-cols-2">
            <Card><CardHeader><CardTitle className="text-base">Customer</CardTitle></CardHeader>
              <CardContent className="grid gap-1 text-sm">
                <Link href={`/admin/customers/${o.customer.id}`} className="font-medium text-primary hover:underline">{o.contact.name}</Link>
                <span className="text-muted-foreground">{o.contact.email}</span><span className="text-muted-foreground">{o.contact.phone}</span>
                {o.membership?.plan_name && <span className="text-xs">Member: {o.membership.plan_name}</span>}
              </CardContent></Card>
            <Card><CardHeader><CardTitle className="text-base">{o.shipping_method === "pickup" ? "Collection" : "Ship to"}</CardTitle></CardHeader>
              <CardContent><AddressBlock order={o} />{o.customer_note && <p className="mt-3 rounded-md bg-muted px-3 py-2 text-sm">Customer note: {o.customer_note}</p>}</CardContent></Card>
          </div>
          <Card><CardHeader><CardTitle className="text-base">History</CardTitle></CardHeader><CardContent><OrderHistory history={o.history} staff /></CardContent></Card>
        </div>
        <div className="grid min-w-0 content-start gap-6">
          <Card><CardHeader><CardTitle className="text-base">Totals</CardTitle></CardHeader><CardContent className="grid gap-3"><OrderTotals order={o} />
            {"cost_of_goods" in o && (
              <dl className="grid grid-cols-2 gap-1 border-t pt-3 text-sm" aria-label="Cost and profit">
                <dt className="text-muted-foreground">Cost of goods</dt><dd className="text-right tabular">{formatMoney(o.cost_of_goods)}</dd>
                <dt className="text-muted-foreground">Gross profit (goods, before GST)</dt><dd className="text-right font-medium tabular" data-testid="gross-profit">{formatMoney(o.gross_profit)}</dd>
              </dl>
            )}
          </CardContent></Card>
          <Card><CardHeader><CardTitle className="text-base">Payments & refunds</CardTitle></CardHeader><CardContent><PaymentsList order={o} staff /></CardContent></Card>
          <Card>
            <CardHeader><CardTitle className="text-base">Invoice & credit notes</CardTitle></CardHeader>
            <CardContent className="grid gap-3">
              <DocumentsList documents={o.documents} onDownload={(d) => fulfilmentAdminService.downloadInvoice(d.id, d.number)}
                emptyText={o.status === "cancelled" ? "No invoice: cancelled before dispatch." : "Issued automatically when the order is dispatched."} />
              {o.can_invoice && (
                <Button variant="outline" size="sm" className="justify-self-start" disabled={busy === "invoice"} data-testid="generate-invoice" onClick={async () => {
                  setBusy("invoice");
                  try { setFresh(await fulfilmentAdminService.generateInvoice(o.id)); toast.success("Invoice issued"); }
                  catch (err) { toast.error(apiErrorMessage(err)); } finally { setBusy(null); }
                }}>{busy === "invoice" ? <Loader2 className="animate-spin" /> : <FileText />} Issue invoice now</Button>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <CancelDialog open={cancelling} onOpenChange={setCancelling} title={`Cancel ${o.order_number}?`}
        description={`Stock goes back to inventory and any voucher use is released.${Number(o.refundable) > 0 && o.payment_method === "online" ? ` ${formatMoney(o.refundable)} is refunded to the customer through the gateway.` : ""}`}
        onConfirm={async (reason) => { setFresh(await orderAdminService.cancel(o.id, reason)); toast.success("Order cancelled"); }} />
      {refunding && <RefundDialog order={o} open={refunding} onOpenChange={setRefunding} onDone={(x) => { setFresh(x); reload(); }} />}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="orders.manage">
      <OrderDetail />
    </RequirePermission>
  );
}

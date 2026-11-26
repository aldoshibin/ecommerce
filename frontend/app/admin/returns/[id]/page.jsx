"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Check, Loader2, PackageCheck, Undo2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ReturnStatusBadge } from "@/components/orders/FulfilmentBits";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ProductImage } from "@/components/store/ProductCard";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { fulfilmentAdminService } from "@/services/fulfilment.service";

function ReturnDetail() {
  const { id } = useParams();
  const fetcher = useCallback(() => fulfilmentAdminService.getReturn(id), [id]);
  const { data, error } = useApiQuery(fetcher);
  const [fresh, setFresh] = useState(null);
  const r = fresh ?? data;
  const [note, setNote] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [conditions, setConditions] = useState({});
  const [method, setMethod] = useState("upi");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(null);

  if (error) return <EmptyState title="Return not found" description={error} />;
  if (!r) return <Skeleton className="h-96 rounded-2xl" />;

  const act = async (name, fn, ok) => {
    setBusy(name);
    try {
      setFresh(await fn());
      toast.success(ok);
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const cod = r.order.payment_method === "cod";
  const allSet = r.items.every((i) => conditions[i.id]);
  const timeline = [["Requested", r.requested_at], ["Approved", r.approved_at], ["Received", r.received_at], ["Refunded", r.refunded_at]].filter(([, t]) => t);

  return (
    <>
      <Link href="/admin/returns" className="mb-4 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Returns</Link>
      <PageHeader title={<span className="flex flex-wrap items-center gap-3"><span className="font-mono">{r.number}</span><ReturnStatusBadge status={r.status} /></span>}
        description={<>For order <Link href={`/admin/orders/${r.order.id}`} className="font-mono text-primary hover:underline">{r.order.order_number}</Link> · {r.order.customer} · {r.order.phone || r.order.email}</>} />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid min-w-0 content-start gap-6">
          <Card>
            <CardHeader><CardTitle className="text-base">Items</CardTitle></CardHeader>
            <CardContent>
              <ul className="divide-y">
                {r.items.map((i) => (
                  <li key={i.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                    <span className="size-11 shrink-0 rounded-lg border bg-white p-0.5"><ProductImage image={i.image_url ? { thumb_url: i.image_url } : null} alt="" className="size-full" /></span>
                    <span className="flex-1">
                      <span className="block font-medium">{i.quantity} × {i.name}</span>
                      <span className="font-mono text-xs text-muted-foreground">{i.sku}</span>
                      {i.condition && <span className="block text-xs">{i.condition === "resaleable" ? "Resaleable" : "Damaged"}{i.restocked ? " · back in stock" : " · not restocked"}</span>}
                    </span>
                    {r.status === "approved" && (
                      <span className="flex gap-1" role="radiogroup" aria-label={`Condition of ${i.name}`}>
                        {[["resaleable", "Resaleable"], ["damaged", "Damaged"]].map(([v, label]) => (
                          <Button key={v} type="button" size="sm" role="radio" aria-checked={conditions[i.id] === v}
                            variant={conditions[i.id] === v ? "default" : "outline"} onClick={() => setConditions((c) => ({ ...c, [i.id]: v }))}>{label}</Button>
                        ))}
                      </span>
                    )}
                    <span className="w-24 text-right font-medium tabular">{formatMoney(i.refund_amount)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-sm"><span className="font-medium">{r.reason_label}</span>{r.comments ? ` — “${r.comments}”` : ""}</p>
            </CardContent>
          </Card>

          {r.next.length > 0 && (
            <Card>
              <CardHeader><CardTitle className="text-base">Next step</CardTitle></CardHeader>
              <CardContent className="grid gap-4">
                {r.status === "requested" && (
                  <div className="grid gap-2">
                    <Label htmlFor="approve-note">Note for the customer (optional)</Label>
                    <Input id="approve-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={255} placeholder="e.g. Courier pickup on Monday" />
                    <Button className="justify-self-start" disabled={!!busy} data-testid="approve-return"
                      onClick={() => act("approve", () => fulfilmentAdminService.approveReturn(r.id, note.trim()), "Return approved")}>
                      {busy === "approve" ? <Loader2 className="animate-spin" /> : <Check />} Approve
                    </Button>
                  </div>
                )}
                {r.status === "approved" && (
                  <Button className="justify-self-start" disabled={!!busy || !allSet} data-testid="receive-return"
                    onClick={() => act("receive", () => fulfilmentAdminService.receiveReturn(r.id, {
                      items: r.items.map((i) => ({ return_item_id: i.id, condition: conditions[i.id] })),
                    }), "Items received")}>
                    {busy === "receive" ? <Loader2 className="animate-spin" /> : <PackageCheck />} {allSet ? "Mark received" : "Set each item's condition, then mark received"}
                  </Button>
                )}
                {r.status === "received" && (
                  <div className="grid gap-3">
                    <p className="text-sm">
                      Refund <strong className="tabular">{formatMoney(r.refund_amount)}</strong>{r.includes_shipping ? " (includes the delivery charge)" : ""}
                      {cod ? " — record how you paid the customer back." : " — back to the customer's original payment method through the gateway."}
                    </p>
                    {cod && (
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div className="grid gap-1.5">
                          <Label htmlFor="refund-method">Paid back by</Label>
                          <select id="refund-method" value={method} onChange={(e) => setMethod(e.target.value)} className="h-9 rounded-md border bg-card px-3 text-sm">
                            <option value="upi">UPI</option><option value="bank_transfer">Bank transfer</option><option value="cash">Cash</option>
                          </select>
                        </div>
                        <div className="grid gap-1.5">
                          <Label htmlFor="refund-ref">Reference</Label>
                          <Input id="refund-ref" value={reference} onChange={(e) => setReference(e.target.value)} disabled={method === "cash"} maxLength={100} />
                        </div>
                      </div>
                    )}
                    <Button className="justify-self-start" disabled={!!busy || (cod && method !== "cash" && !reference.trim())} data-testid="refund-return"
                      onClick={() => act("refund", () => fulfilmentAdminService.refundReturn(r.id, cod ? { method, reference: reference.trim() || null } : {}), "Refunded and credit note issued")}>
                      {busy === "refund" ? <Loader2 className="animate-spin" /> : <Undo2 />} Refund {formatMoney(r.refund_amount)}
                    </Button>
                  </div>
                )}
                {r.next.includes("reject") && (
                  <div className="grid gap-2 border-t pt-4">
                    <Label htmlFor="reject-reason">Reject with reason</Label>
                    <div className="flex flex-wrap gap-2">
                      <Input id="reject-reason" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} maxLength={255} className="max-w-md" />
                      <Button variant="outline" className="text-destructive" disabled={!!busy || rejectReason.trim().length < 3}
                        onClick={() => act("reject", () => fulfilmentAdminService.rejectReturn(r.id, rejectReason.trim()), "Return rejected")}>
                        {busy === "reject" ? <Loader2 className="animate-spin" /> : <X />} Reject
                      </Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>
        <div className="grid content-start gap-6">
          <Card>
            <CardHeader><CardTitle className="text-base">Summary</CardTitle></CardHeader>
            <CardContent className="grid gap-3 text-sm">
              <p className="flex justify-between"><span className="text-muted-foreground">Refund</span><span className="font-semibold tabular" data-testid="return-amount">{formatMoney(r.refund_amount)}</span></p>
              <p className="flex justify-between"><span className="text-muted-foreground">Payment</span><span>{cod ? "Cash on delivery" : "Online"}</span></p>
              {r.credit_note && <p className="flex justify-between"><span className="text-muted-foreground">Credit note</span>
                <button type="button" className="font-mono text-primary hover:underline" onClick={() => fulfilmentAdminService.downloadInvoice(r.credit_note.id, r.credit_note.number).catch((e) => toast.error(apiErrorMessage(e)))}>{r.credit_note.number}</button></p>}
              {r.staff_note && <p className="rounded-md bg-muted px-3 py-2">{r.staff_note}</p>}
              {r.reject_reason && <p className="rounded-md bg-destructive/10 px-3 py-2 text-destructive">Rejected: {r.reject_reason}</p>}
              <ol className="grid gap-1 border-t pt-3">
                {timeline.map(([label, t]) => <li key={label} className={cn("flex justify-between")}><span>{label}</span><span className="text-muted-foreground">{formatDateTime(t)}</span></li>)}
              </ol>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="returns.manage"><ReturnDetail /></RequirePermission>;
}

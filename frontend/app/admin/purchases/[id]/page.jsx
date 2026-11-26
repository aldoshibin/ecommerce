"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Ban, CheckCircle2, IndianRupee, PackageCheck, Send, Trash2, Undo2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { PaymentDialog } from "@/components/admin/purchasing/PaymentDialog";
import { POEditor } from "@/components/admin/purchasing/POEditor";
import { ReceiveDialog } from "@/components/admin/purchasing/ReceiveDialog";
import { ReturnDialog } from "@/components/admin/purchasing/ReturnDialog";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatMoney, formatQty } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { PAYMENT_MODES, PAYMENT_STATUS, PO_STATUS, purchaseService } from "@/services/purchasing.service";

function MoneyRow({ label, value, strong, testid }) {
  return (
    <div className={`flex justify-between ${strong ? "border-t pt-2 font-semibold" : ""}`}>
      <dt className={strong ? "" : "text-muted-foreground"}>{label}</dt>
      <dd className="tabular" data-testid={testid}>{formatMoney(value)}</dd>
    </div>
  );
}

function PODetail({ po, setPo }) {
  const router = useRouter();
  const [dialog, setDialog] = useState(null); // receive | return | pay | cancel | close | confirm:<id> | discard:<id>
  const [reason, setReason] = useState("");
  const [updateCost, setUpdateCost] = useState(true);
  const open = ["ordered", "partially_received"].includes(po.status);
  const canReturn = po.items.some((i) => Number(i.quantity_received) > Number(i.quantity_returned));
  const act = (fn, ok) => async () => {
    try { setPo(await fn()); toast.success(ok); } catch (err) { toast.error(apiErrorMessage(err)); throw err; }
  };
  const [kind, rid] = (dialog ?? "").split(":");
  const receipt = po.receipts.find((r) => String(r.id) === rid);

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="mb-2 -ml-2"><Link href="/admin/purchases"><ArrowLeft /> Purchase orders</Link></Button>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-3 text-2xl font-semibold tracking-tight">
            {po.po_number} <StatusBadge tone={PO_STATUS[po.status].tone}>{PO_STATUS[po.status].label}</StatusBadge>
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            <Link href={`/admin/suppliers/${po.supplier.id}`} className="font-medium text-foreground hover:underline">{po.supplier.name}</Link>
            {" · "}Ordered {formatDate(po.order_date)}{po.expected_date && ` · expected ${formatDate(po.expected_date)}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {open && <Button onClick={() => setDialog("receive")}><PackageCheck /> Receive goods</Button>}
          {Number(po.outstanding) > 0 && <Button variant="outline" onClick={() => setDialog("pay")}><IndianRupee /> Record payment</Button>}
          {canReturn && <Button variant="outline" onClick={() => setDialog("return")}><Undo2 /> Return goods</Button>}
          {po.status === "partially_received" && <Button variant="outline" onClick={() => setDialog("close")}><Ban /> Close order</Button>}
          {po.status === "ordered" && <Button variant="outline" className="text-destructive" onClick={() => setDialog("cancel")}><XCircle /> Cancel</Button>}
        </div>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="grid gap-6">
          <Card>
            <CardHeader><CardTitle>Items</CardTitle></CardHeader>
            <CardContent className="px-0">
              <Table aria-label="Order items">
                <TableHeader><TableRow className="hover:bg-transparent">
                  <TableHead className="pl-6">Product</TableHead><TableHead>Ordered</TableHead><TableHead>Received</TableHead>
                  <TableHead>Returned</TableHead><TableHead>Unit cost</TableHead><TableHead>GST</TableHead><TableHead className="pr-6 text-right">Total</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {po.items.map((i) => (
                    <TableRow key={i.id}>
                      <TableCell className="pl-6"><p className="font-medium">{i.product_name}{i.variant_name && ` – ${i.variant_name}`}</p><p className="font-mono text-xs text-muted-foreground">{i.sku}</p></TableCell>
                      <TableCell className="tabular">{formatQty(i.quantity_ordered)}</TableCell>
                      <TableCell className="tabular">
                        {formatQty(i.quantity_received)}
                        {Number(i.quantity_received) >= Number(i.quantity_ordered) && <CheckCircle2 className="ml-1 inline size-3.5 text-success" />}
                      </TableCell>
                      <TableCell className="tabular">{formatQty(i.quantity_returned)}</TableCell>
                      <TableCell className="tabular">{formatMoney(i.unit_cost)}{Number(i.discount) > 0 && <span className="block text-xs text-muted-foreground">−{formatMoney(i.discount)}</span>}</TableCell>
                      <TableCell>{Number(i.gst_rate)}%</TableCell>
                      <TableCell className="tabular pr-6 text-right">{formatMoney(i.line_total)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Goods receipts</CardTitle></CardHeader>
            <CardContent className="px-0">
              {po.receipts.length === 0 ? <p className="px-6 text-sm text-muted-foreground">Nothing received yet.</p> : (
                <Table aria-label="Goods receipts">
                  <TableHeader><TableRow className="hover:bg-transparent">
                    <TableHead className="pl-6">GRN</TableHead><TableHead>Received</TableHead><TableHead>Invoice</TableHead>
                    <TableHead>Value</TableHead><TableHead>Status</TableHead><TableHead className="pr-6" />
                  </TableRow></TableHeader>
                  <TableBody>
                    {po.receipts.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell className="pl-6 font-mono text-xs">{r.grn_number}</TableCell>
                        <TableCell>{formatDate(r.received_date)}</TableCell>
                        <TableCell className="text-muted-foreground">{r.supplier_invoice_no || "—"}</TableCell>
                        <TableCell className="tabular">{formatMoney(r.total)}</TableCell>
                        <TableCell><StatusBadge tone={r.status === "confirmed" ? "success" : "warning"}>{r.status === "confirmed" ? "In stock" : "Draft"}</StatusBadge></TableCell>
                        <TableCell className="pr-6 text-right whitespace-nowrap">
                          {r.status === "draft" && (
                            <>
                              <Button size="sm" onClick={() => setDialog(`confirm:${r.id}`)}>Confirm</Button>
                              <Button size="icon" variant="ghost" aria-label={`Discard ${r.grn_number}`} onClick={() => setDialog(`discard:${r.id}`)}><Trash2 /></Button>
                            </>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          {(po.returns.length > 0 || po.payments.length > 0) && (
            <Card>
              <CardHeader><CardTitle>Returns & payments</CardTitle></CardHeader>
              <CardContent className="px-0">
                <Table aria-label="Returns and payments">
                  <TableBody>
                    {po.returns.map((r) => (
                      <TableRow key={`r${r.id}`}>
                        <TableCell className="pl-6 font-mono text-xs">{r.return_number}</TableCell><TableCell>{formatDate(r.return_date)}</TableCell>
                        <TableCell>Return · {r.reason}</TableCell><TableCell className="tabular pr-6 text-right text-destructive">−{formatMoney(r.total)}</TableCell>
                      </TableRow>
                    ))}
                    {po.payments.map((p) => (
                      <TableRow key={`p${p.id}`}>
                        <TableCell className="pl-6 font-mono text-xs">{p.payment_number}</TableCell><TableCell>{formatDate(p.paid_on)}</TableCell>
                        <TableCell>Payment · {PAYMENT_MODES.find((m) => m.value === p.mode)?.label.split(" (")[0]}{p.reference_no && ` · ${p.reference_no}`}</TableCell>
                        <TableCell className="tabular pr-6 text-right">{formatMoney(p.amount)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </div>

        <div className="grid gap-6 lg:sticky lg:top-24">
          <Card>
            <CardHeader><CardTitle>Order value</CardTitle></CardHeader>
            <CardContent>
              <dl className="grid gap-1.5 text-sm">
                <MoneyRow label="Taxable value" value={po.taxable_value} />
                {po.is_interstate ? <MoneyRow label="IGST" value={po.igst} /> : <><MoneyRow label="CGST" value={po.cgst} /><MoneyRow label="SGST" value={po.sgst} /></>}
                <MoneyRow label="Order total" value={po.total} strong />
              </dl>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>Account</CardTitle>
              <StatusBadge tone={PAYMENT_STATUS[po.payment_status].tone} dot={false}>{PAYMENT_STATUS[po.payment_status].label}</StatusBadge>
            </CardHeader>
            <CardContent>
              <dl className="grid gap-1.5 text-sm">
                <MoneyRow label="Goods received" value={po.received_value} testid="received-value" />
                <MoneyRow label="Returned" value={po.returned_value} />
                <MoneyRow label="Paid" value={po.paid} />
                <MoneyRow label="Outstanding" value={po.outstanding} strong testid="outstanding" />
              </dl>
              <p className="mt-2 text-xs text-muted-foreground">You owe for goods received, not for the whole order.</p>
            </CardContent>
          </Card>
        </div>
      </div>

      {dialog === "receive" && <ReceiveDialog po={po} onClose={() => setDialog(null)} onSaved={setPo} />}
      {dialog === "return" && <ReturnDialog po={po} onClose={() => setDialog(null)} onSaved={setPo} />}
      {dialog === "pay" && <PaymentDialog supplier={po.supplier} order={po} onClose={() => setDialog(null)}
        onSaved={async () => setPo(await purchaseService.get(po.id))} />}
      <ConfirmDialog open={kind === "confirm"} onOpenChange={(o) => !o && setDialog(null)} title={`Confirm ${receipt?.grn_number}?`}
        description="The received quantities are added to stock now. This can't be undone (use a return instead)." confirmLabel="Confirm & add to stock"
        onConfirm={act(() => purchaseService.confirmReceipt(po.id, receipt.id, updateCost), "Receipt confirmed. Stock updated.")}>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={updateCost} onChange={(e) => setUpdateCost(e.target.checked)} />
          Update product purchase costs from this receipt
        </label>
      </ConfirmDialog>
      <ConfirmDialog open={kind === "discard"} onOpenChange={(o) => !o && setDialog(null)} destructive title={`Discard ${receipt?.grn_number}?`}
        confirmLabel="Discard draft" onConfirm={act(() => purchaseService.deleteReceipt(po.id, receipt.id), "Draft receipt discarded")} />
      {["cancel", "close"].map((k) => (
        <ConfirmDialog key={k} open={dialog === k} onOpenChange={(o) => !o && setDialog(null)} destructive={k === "cancel"}
          title={k === "cancel" ? `Cancel ${po.po_number}?` : `Close ${po.po_number}?`}
          description={k === "cancel" ? "Nothing has been received. The order is voided." : "Items not yet received won't be delivered. Received stock stays."}
          confirmLabel={k === "cancel" ? "Cancel order" : "Close order"}
          onConfirm={act(() => (k === "cancel" ? purchaseService.cancel(po.id, reason || null) : purchaseService.close(po.id, reason || null)),
            k === "cancel" ? "Order cancelled" : "Order closed")}>
          <div className="grid gap-2"><Label htmlFor={`${k}_reason`}>Reason (optional)</Label>
            <Textarea id={`${k}_reason`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={255} /></div>
        </ConfirmDialog>
      ))}
      {po.status === "cancelled" && <p className="mt-6 text-sm text-muted-foreground">This order was cancelled. <Button variant="link" className="px-0" onClick={() => router.push("/admin/purchases/new")}>Start a new one</Button></p>}
    </>
  );
}

function PurchaseOrderPage() {
  const { id } = useParams();
  const router = useRouter();
  const fetcher = useCallback(() => purchaseService.get(id), [id]);
  const { data, error } = useApiQuery(fetcher);
  const [latest, setLatest] = useState(null);
  const [rev, setRev] = useState(0);
  const [confirm, setConfirm] = useState(null); // place | delete
  const po = latest && data && latest.id === data.id ? latest : data;
  const setPo = (p) => { setLatest(p); setRev((r) => r + 1); };

  if (error) return <EmptyState title="Purchase order not found" description={error} />;
  if (!po) return <Skeleton className="h-96" />;
  if (po.status !== "draft") return <PODetail po={po} setPo={setPo} />;

  return (
    <>
      <POEditor key={rev} po={po} onSaved={setPo} actions={
        <>
          <Button type="button" variant="ghost" className="text-destructive" onClick={() => setConfirm("delete")}><Trash2 /> Delete</Button>
          <Button type="button" variant="outline" onClick={() => setConfirm("place")}><Send /> Place order</Button>
        </>
      } />
      <ConfirmDialog open={confirm === "place"} onOpenChange={(o) => !o && setConfirm(null)} title={`Place ${po.po_number}?`}
        description="Save any edits first. Once placed, the order can't be edited and goods can be received against it." confirmLabel="Place order"
        onConfirm={async () => { try { setPo(await purchaseService.place(po.id)); toast.success("Order placed"); } catch (err) { toast.error(apiErrorMessage(err)); throw err; } }} />
      <ConfirmDialog open={confirm === "delete"} onOpenChange={(o) => !o && setConfirm(null)} destructive title={`Delete draft ${po.po_number}?`} confirmLabel="Delete"
        onConfirm={async () => { try { await purchaseService.remove(po.id); toast.success("Draft deleted"); router.replace("/admin/purchases"); } catch (err) { toast.error(apiErrorMessage(err)); throw err; } }} />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="purchases.manage"><PurchaseOrderPage /></RequirePermission>;
}

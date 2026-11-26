"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { FormField } from "@/components/shared/FormField";
import { formatQty } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { purchaseService } from "@/services/purchasing.service";

const today = () => new Date().toLocaleDateString("en-CA");

/** Receive goods against an order: save as a draft GRN, or confirm straight away (which adds the stock). */
export function ReceiveDialog({ po, onClose, onSaved }) {
  const pending = po.items.filter((i) => Number(i.quantity_pending) > 0);
  const [updateCost, setUpdateCost] = useState(true);
  const [mode, setMode] = useState(null);
  const {
    register, handleSubmit, setError,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      received_date: today(), supplier_invoice_no: "", supplier_invoice_date: "",
      lines: pending.map((i) => ({ po_item_id: i.id, quantity: String(Number(i.quantity_pending)), unit_cost: "" })),
    },
  });

  const submit = (confirm) => async (v) => {
    setMode(confirm ? "confirm" : "draft");
    const items = v.lines.filter((l) => Number(l.quantity) > 0).map((l) => ({ po_item_id: l.po_item_id, quantity: l.quantity, unit_cost: l.unit_cost || null }));
    if (!items.length) { setMode(null); return toast.error("Enter a quantity for at least one item"); }
    try {
      let saved = await purchaseService.createReceipt(po.id, {
        received_date: v.received_date || null, supplier_invoice_no: v.supplier_invoice_no || null,
        supplier_invoice_date: v.supplier_invoice_date || null, items,
      });
      const grn = saved.receipts[saved.receipts.length - 1];
      if (confirm) {
        saved = await purchaseService.confirmReceipt(po.id, grn.id, updateCost);
        toast.success(`${grn.grn_number} confirmed. Stock updated.`);
      } else {
        toast.success(`${grn.grn_number} saved as draft. Stock changes when you confirm it.`);
      }
      onSaved(saved);
      onClose();
    } catch (err) {
      // map "items.N.quantity" from the API back onto the visible lines
      const map = new Map(items.map((it, n) => [n, v.lines.findIndex((l) => l.po_item_id === it.po_item_id)]));
      let mapped = false;
      for (const fe of err?.response?.data?.errors ?? []) {
        const m = /^items\.(\d+)\.(\w+)$/.exec(fe.field ?? "");
        if (m) { setError(`lines.${map.get(Number(m[1]))}.${m[2]}`, { message: fe.message }); mapped = true; }
      }
      if (!mapped && !applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    } finally {
      setMode(null);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Receive goods · {po.po_number}</DialogTitle>
          <DialogDescription>Enter what actually arrived. Leave the cost blank to use the order price.</DialogDescription>
        </DialogHeader>
        <form id="receive-form" noValidate onSubmit={(e) => { e.preventDefault(); e.stopPropagation(); }} className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <FormField id="rc_date" label="Received on" type="date" max={today()} error={errors.received_date} {...register("received_date")} />
            <FormField id="rc_inv" label="Supplier invoice no." error={errors.supplier_invoice_no} {...register("supplier_invoice_no")} />
            <FormField id="rc_inv_date" label="Invoice date" type="date" max={today()} error={errors.supplier_invoice_date} {...register("supplier_invoice_date")} />
          </div>
          <div className="-mx-6 max-h-80 overflow-auto">
            <Table aria-label="Items to receive">
              <TableHeader><TableRow className="hover:bg-transparent">
                <TableHead className="pl-6">Product</TableHead><TableHead>Pending</TableHead>
                <TableHead className="w-32">Receiving</TableHead><TableHead className="w-36 pr-6">Unit cost ₹ (optional)</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {pending.map((i, n) => {
                  const e = errors.lines?.[n] ?? {};
                  return (
                    <TableRow key={i.id} className="align-top">
                      <TableCell className="pl-6"><p className="font-medium">{i.product_name}{i.variant_name && ` – ${i.variant_name}`}</p>
                        <p className="font-mono text-xs text-muted-foreground">{i.sku}</p></TableCell>
                      <TableCell className="tabular">{formatQty(i.quantity_pending)} {i.unit}</TableCell>
                      <TableCell>
                        <Input aria-label={`Quantity received for ${i.sku}`} inputMode="decimal" aria-invalid={!!e.quantity}
                          {...register(`lines.${n}.quantity`, { pattern: { value: /^\d+(\.\d{1,3})?$/, message: "Invalid" } })} />
                        {e.quantity && <p className="mt-1 text-xs text-destructive">{e.quantity.message}</p>}
                      </TableCell>
                      <TableCell className="pr-6">
                        <Input aria-label={`Unit cost for ${i.sku}`} inputMode="decimal" placeholder={i.unit_cost} aria-invalid={!!e.unit_cost}
                          {...register(`lines.${n}.unit_cost`, { pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Invalid" } })} />
                        {e.unit_cost && <p className="mt-1 text-xs text-destructive">{e.unit_cost.message}</p>}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={updateCost} onChange={(e) => setUpdateCost(e.target.checked)} />
            <Label asChild><span>Update each product&apos;s purchase cost to this receipt&apos;s cost</span></Label>
          </label>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button variant="outline" disabled={isSubmitting} onClick={handleSubmit(submit(false))}>
            {mode === "draft" && <Loader2 className="animate-spin" />} Save as draft
          </Button>
          <Button disabled={isSubmitting} onClick={handleSubmit(submit(true))}>
            {mode === "confirm" && <Loader2 className="animate-spin" />} Confirm &amp; add to stock
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

"use client";

import { useForm } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { FormField } from "@/components/shared/FormField";
import { formatQty } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { purchaseService } from "@/services/purchasing.service";

/** Send received goods back to the supplier (debit note). Removes the stock immediately. */
export function ReturnDialog({ po, onClose, onSaved }) {
  const returnable = po.items
    .map((i) => ({ ...i, max: Number(i.quantity_received) - Number(i.quantity_returned) }))
    .filter((i) => i.max > 0);
  const {
    register, handleSubmit, setError,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { reason: "", lines: returnable.map((i) => ({ po_item_id: i.id, quantity: "" })) } });

  const submit = async (v) => {
    const items = v.lines.filter((l) => Number(l.quantity) > 0);
    if (!items.length) return toast.error("Enter a quantity to return");
    try {
      const saved = await purchaseService.createReturn(po.id, { reason: v.reason, items });
      const ret = saved.returns[saved.returns.length - 1];
      toast.success(`${ret.return_number} recorded. Stock reduced.`);
      onSaved(saved);
      onClose();
    } catch (err) {
      let mapped = false;
      for (const fe of err?.response?.data?.errors ?? []) {
        const m = /^items\.(\d+)\.quantity$/.exec(fe.field ?? "");
        if (m) {
          const idx = v.lines.findIndex((l) => l.po_item_id === items[Number(m[1])].po_item_id);
          setError(`lines.${idx}.quantity`, { message: fe.message });
          mapped = true;
        } else if (fe.field === "reason") {
          setError("reason", { message: fe.message });
          mapped = true;
        }
      }
      if (!mapped) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Return goods · {po.po_number}</DialogTitle>
          <DialogDescription>Only received items can be returned. Their value is deducted from what you owe the supplier.</DialogDescription>
        </DialogHeader>
        <form id="return-form" noValidate onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} className="grid gap-4">
          <div className="-mx-6">
            <Table aria-label="Items to return">
              <TableHeader><TableRow className="hover:bg-transparent">
                <TableHead className="pl-6">Product</TableHead><TableHead>Can return</TableHead><TableHead className="w-32 pr-6">Return qty</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {returnable.map((i, n) => (
                  <TableRow key={i.id} className="align-top">
                    <TableCell className="pl-6"><p className="font-medium">{i.product_name}</p><p className="font-mono text-xs text-muted-foreground">{i.sku}</p></TableCell>
                    <TableCell className="tabular">{formatQty(i.max)} {i.unit}</TableCell>
                    <TableCell className="pr-6">
                      <Input aria-label={`Return quantity for ${i.sku}`} inputMode="decimal" placeholder="0"
                        {...register(`lines.${n}.quantity`, { validate: (val) => !val || (Number(val) >= 0 && Number(val) <= i.max) || `Max ${i.max}` })} />
                      {errors.lines?.[n]?.quantity && <p className="mt-1 text-xs text-destructive">{errors.lines[n].quantity.message}</p>}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <FormField id="ret_reason" label="Reason" placeholder="e.g. Damaged in transit" error={errors.reason}
            {...register("reason", { required: "Give a reason", minLength: { value: 3, message: "Too short" } })} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="return-form" variant="destructive" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} Record return
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

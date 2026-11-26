"use client";

import { useForm, useWatch } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { NativeSelect } from "@/components/ui/native-select";
import { FormField } from "@/components/shared/FormField";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { PAYMENT_MODES, purchaseService } from "@/services/purchasing.service";

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time

/** Record a payment to a supplier, optionally against one purchase order. */
export function PaymentDialog({ supplier, order, onClose, onSaved }) {
  const outstanding = order ? Number(order.outstanding) : null;
  const {
    register, control, handleSubmit, setError,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: { amount: outstanding > 0 ? order.outstanding : "", mode: "bank_transfer", reference_no: "", paid_on: today(), notes: "" },
  });
  const mode = useWatch({ control, name: "mode" });

  const submit = async (v) => {
    try {
      const p = await purchaseService.recordPayment({
        supplier_id: supplier.id, purchase_order_id: order?.id ?? null, amount: v.amount, mode: v.mode,
        reference_no: v.reference_no || null, paid_on: v.paid_on, notes: v.notes || null,
      });
      toast.success(`Payment ${p.payment_number} of ${formatMoney(p.amount)} recorded`);
      onSaved();
      onClose();
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Record payment to {supplier.name}</DialogTitle>
          <DialogDescription>
            {order ? `Against ${order.po_number}. Outstanding: ${formatMoney(order.outstanding)}.` : "Not linked to an order (e.g. an advance)."}
          </DialogDescription>
        </DialogHeader>
        <form id="payment-form" onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} noValidate className="grid gap-4 sm:grid-cols-2">
          <FormField id="pay_amount" label="Amount (₹)" inputMode="decimal" error={errors.amount}
            {...register("amount", { required: "Enter an amount", pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Up to 2 decimals" } })} />
          <FormField id="pay_date" label="Paid on" type="date" max={today()} error={errors.paid_on} {...register("paid_on", { required: "Required" })} />
          <FormField id="pay_mode" label="Mode" error={errors.mode}>
            <NativeSelect id="pay_mode" {...register("mode")}>
              {PAYMENT_MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="pay_ref" label={mode === "cheque" ? "Cheque number" : "Reference / UTR"} error={errors.reference_no}
            {...register("reference_no", { validate: (v, all) => !["bank_transfer", "upi", "cheque"].includes(all.mode) || !!v.trim() || "Required for this payment mode" })} />
          <FormField id="pay_notes" label="Notes" className="sm:col-span-2" error={errors.notes} {...register("notes")} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="payment-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} Record payment
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

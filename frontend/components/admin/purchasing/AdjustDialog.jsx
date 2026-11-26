"use client";

import { useForm, useWatch } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { NativeSelect } from "@/components/ui/native-select";
import { FormField } from "@/components/shared/FormField";
import { useAuth } from "@/context/AuthContext";
import { formatQty } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors, cn } from "@/lib/utils";
import { inventoryService } from "@/services/purchasing.service";

const REASONS = {
  in: [["found", "Found / recovered"], ["count_correction", "Stock count correction"], ["other", "Other"]],
  out: [["damaged", "Damaged"], ["expired", "Expired"], ["lost", "Lost / stolen"], ["count_correction", "Stock count correction"], ["other", "Other"]],
};

export function AdjustDialog({ row, onClose, onSaved }) {
  const { hasPermission } = useAuth();
  const canCost = hasPermission("products.view_cost");
  const {
    register, control, handleSubmit, setError, setValue,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { direction: "out", quantity: "", reason: "damaged", note: "", unit_cost: "" } });
  const [direction, reason] = useWatch({ control, name: ["direction", "reason"] });

  const submit = async (v) => {
    try {
      const r = await inventoryService.adjust({ variant_id: row.variant_id, direction: v.direction, quantity: v.quantity, reason: v.reason,
        note: v.note || null, unit_cost: v.direction === "in" && canCost && v.unit_cost ? v.unit_cost : null });
      toast.success(`Stock adjusted. ${row.sku} now has ${formatQty(r.balance_after)} ${row.unit}.`);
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
          <DialogTitle>Adjust stock</DialogTitle>
          <DialogDescription>{row.product_name}{row.variant_name && ` – ${row.variant_name}`} · {row.sku} · {formatQty(row.available)} {row.unit} available</DialogDescription>
        </DialogHeader>
        <form id="adjust-form" noValidate onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} className="grid gap-4 sm:grid-cols-2">
          <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1 sm:col-span-2" role="radiogroup" aria-label="Direction">
            {[["out", "Remove stock"], ["in", "Add stock"]].map(([val, label]) => (
              <button key={val} type="button" role="radio" aria-checked={direction === val}
                onClick={() => { setValue("direction", val); setValue("reason", REASONS[val][0][0]); }}
                className={cn("rounded-md px-3 py-1.5 text-sm font-medium transition-colors", direction === val ? "bg-card shadow-xs" : "text-muted-foreground")}>
                {label}
              </button>
            ))}
          </div>
          <FormField id="adj_qty" label={`Quantity (${row.unit})`} inputMode="decimal" error={errors.quantity}
            {...register("quantity", { required: "Enter a quantity", pattern: { value: /^\d+(\.\d{1,3})?$/, message: "Invalid quantity" } })} />
          <FormField id="adj_reason" label="Reason" error={errors.reason}>
            <NativeSelect id="adj_reason" {...register("reason")}>
              {REASONS[direction].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </NativeSelect>
          </FormField>
          {direction === "in" && canCost && (
            <FormField id="adj_cost" label="Unit cost ₹ (optional)" inputMode="decimal" hint="Used for stock valuation" error={errors.unit_cost} {...register("unit_cost")} />
          )}
          <FormField id="adj_note" label={["other", "count_correction"].includes(reason) ? "Note (required)" : "Note"} className="sm:col-span-2" error={errors.note}
            {...register("note", { validate: (v, all) => !["other", "count_correction"].includes(all.reason) || !!v.trim() || "Explain this adjustment" })} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="adjust-form" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} Save adjustment</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

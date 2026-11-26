"use client";

import { Controller, useForm } from "react-hook-form";
import { GSTIN_EXAMPLE, gstinProblem } from "@/lib/gstin";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/shared/FormField";
import { nullify } from "@/components/admin/products/constants";
import { INDIAN_STATES } from "@/lib/indian-states";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { supplierService } from "@/services/purchasing.service";

export function SupplierDialog({ supplier, onClose, onSaved }) {
  const editing = !!supplier?.id;
  const {
    register, control, handleSubmit, setError, setValue,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      name: supplier?.name ?? "", contact_person: supplier?.contact_person ?? "", email: supplier?.email ?? "",
      phone: supplier?.phone ?? "", gstin: supplier?.gstin ?? "", state_code: supplier?.state_code ?? "",
      address: supplier?.address ?? "", city: supplier?.city ?? "", pincode: supplier?.pincode ?? "",
      payment_terms_days: supplier?.payment_terms_days ?? 30, opening_balance: supplier?.opening_balance ?? "0",
      notes: supplier?.notes ?? "", is_active: supplier?.is_active ?? true,
    },
  });

  const submit = async (v) => {
    const payload = Object.fromEntries(Object.entries(v).map(([k, val]) => [k, typeof val === "string" ? nullify(val.trim()) : val]));
    payload.payment_terms_days = Number(v.payment_terms_days) || 0;
    payload.opening_balance = v.opening_balance || "0";
    try {
      const saved = editing ? await supplierService.update(supplier.id, payload) : await supplierService.create(payload);
      toast.success(editing ? "Supplier updated" : `Supplier ${saved.code} added`);
      onSaved(saved);
      onClose();
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{editing ? `Edit ${supplier.name}` : "Add supplier"}</DialogTitle>
          <DialogDescription>The supplier&apos;s state decides whether purchases carry CGST + SGST or IGST.</DialogDescription>
        </DialogHeader>
        <form id="supplier-form" onSubmit={handleSubmit(submit)} noValidate className="grid gap-4 sm:grid-cols-2">
          <FormField id="sp_name" label="Supplier name" className="sm:col-span-2" error={errors.name} {...register("name", { required: "Name is required" })} />
          <FormField id="sp_contact" label="Contact person" error={errors.contact_person} {...register("contact_person")} />
          <FormField id="sp_phone" label="Phone" type="tel" error={errors.phone} {...register("phone")} />
          <FormField id="sp_email" label="Email" type="email" error={errors.email} {...register("email")} />
          <FormField id="sp_gstin" label="GSTIN" inputClassName="font-mono uppercase" maxLength={15} error={errors.gstin}
            placeholder={GSTIN_EXAMPLE} hint="Optional. 15 characters; the 14th is always Z."
            {...register("gstin", {
              setValueAs: (v) => String(v ?? "").trim().toUpperCase(),
              validate: (v) => (!v ? true : gstinProblem(v) ?? true),
              onChange: (e) => {
                const code = e.target.value.slice(0, 2);
                if (/^\d{2}$/.test(code) && INDIAN_STATES.some((s) => s.code === code)) setValue("state_code", code);
              },
            })} />
          <FormField id="sp_state" label="State" error={errors.state_code} hint="Filled from the GSTIN when you type one.">
            <NativeSelect id="sp_state" aria-invalid={!!errors.state_code} {...register("state_code", { required: "Select a state" })}>
              <option value="">Select state</option>
              {INDIAN_STATES.map((s) => <option key={s.code} value={s.code}>{s.name} ({s.code})</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="sp_city" label="City" error={errors.city} {...register("city")} />
          <FormField id="sp_address" label="Address" className="sm:col-span-2" error={errors.address}>
            <Textarea id="sp_address" rows={2} {...register("address")} />
          </FormField>
          <FormField id="sp_pin" label="PIN code" inputMode="numeric" maxLength={6} error={errors.pincode} {...register("pincode")} />
          <FormField id="sp_terms" label="Payment terms (days)" type="number" min={0} error={errors.payment_terms_days} {...register("payment_terms_days")} />
          <FormField id="sp_opening" label="Opening balance owed (₹)" inputMode="decimal" error={errors.opening_balance}
            hint="What you already owed this supplier before using this system." {...register("opening_balance")} />
          <div className="flex items-center justify-between self-end rounded-md border px-3 py-2">
            <Label htmlFor="sp_active">Active</Label>
            <Controller control={control} name="is_active" render={({ field }) => <Switch id="sp_active" checked={field.value} onCheckedChange={field.onChange} />} />
          </div>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="supplier-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save changes" : "Add supplier"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

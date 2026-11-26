"use client";

import { useForm } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/shared/FormField";
import { Label } from "@/components/ui/label";
import { applyFieldErrors } from "@/lib/utils";
import { INDIAN_STATES } from "@/lib/indian-states";

const EMPTY = {
  label: "Home",
  full_name: "",
  phone: "",
  line1: "",
  line2: "",
  landmark: "",
  city: "",
  state_code: "",
  pincode: "",
  is_default: false,
};

export function AddressForm({ initial, onSubmit, onCancel, submitLabel = "Save address" }) {
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { ...EMPTY, ...initial } });

  const submit = async (values) => {
    const state = INDIAN_STATES.find((s) => s.code === values.state_code);
    try {
      await onSubmit({ ...values, state: state?.name ?? "", line2: values.line2 || null, landmark: values.landmark || null });
    } catch (err) {
      if (!applyFieldErrors(err, setError)) throw err;
    }
  };

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4 sm:grid-cols-2" noValidate>
      <FormField id="full_name" label="Full name" error={errors.full_name} {...register("full_name", { required: "Required" })} />
      <FormField
        id="phone"
        label="Mobile number"
        type="tel"
        inputMode="numeric"
        error={errors.phone}
        {...register("phone", {
          required: "Required",
          validate: (v) => /^(\+?91|0)?[6-9]\d{9}$/.test(v.replace(/[\s-]/g, "")) || "Enter a valid 10-digit mobile number",
        })}
      />
      <FormField
        id="line1"
        label="House / flat, street"
        className="sm:col-span-2"
        error={errors.line1}
        {...register("line1", { required: "Required", minLength: { value: 3, message: "Too short" } })}
      />
      <FormField id="line2" label="Area / locality (optional)" error={errors.line2} {...register("line2")} />
      <FormField id="landmark" label="Landmark (optional)" error={errors.landmark} {...register("landmark")} />
      <FormField id="city" label="City" error={errors.city} {...register("city", { required: "Required" })} />
      <FormField
        id="pincode"
        label="PIN code"
        inputMode="numeric"
        maxLength={6}
        error={errors.pincode}
        {...register("pincode", { required: "Required", pattern: { value: /^[1-9]\d{5}$/, message: "Enter a valid 6-digit PIN code" } })}
      />
      <FormField id="state_code" label="State" error={errors.state_code}>
        <select
          id="state_code"
          aria-invalid={!!errors.state_code}
          className="h-10 rounded-md border border-input bg-card px-3 text-sm shadow-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/30 aria-invalid:border-destructive"
          {...register("state_code", { required: "Select a state" })}
        >
          <option value="">Select state</option>
          {INDIAN_STATES.map((s) => (
            <option key={s.code} value={s.code}>
              {s.name}
            </option>
          ))}
        </select>
      </FormField>
      <FormField id="label" label="Label" placeholder="Home, Office…" error={errors.label} {...register("label")} />
      <div className="flex items-center gap-2 sm:col-span-2">
        <input id="is_default" type="checkbox" className="size-4 accent-[var(--primary)]" {...register("is_default")} />
        <Label htmlFor="is_default" className="font-normal">
          Make this my default delivery address
        </Label>
      </div>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting && <Loader2 className="animate-spin" />} {submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}

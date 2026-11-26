"use client";

import { Controller, useForm, useWatch } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/shared/FormField";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { planAdminService } from "@/services/membership.service";

const MONEY = { value: /^\d+(\.\d{1,2})?$/, message: "Up to 2 decimals" };

function SwitchRow({ control, name, id, label, hint }) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-md border px-3 py-2">
      <div>
        <Label htmlFor={id}>{label}</Label>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
      <Controller control={control} name={name} render={({ field }) => <Switch id={id} checked={field.value} onCheckedChange={field.onChange} />} />
    </div>
  );
}

/** Create / edit a plan. GST rates come from Settings; the fee split is computed by the API on save. */
export function PlanForm({ plan, gstRates, onSaved }) {
  const editing = !!plan;
  const {
    register, control, handleSubmit, setError,
    formState: { errors, isSubmitting, isDirty },
  } = useForm({
    defaultValues: {
      name: plan?.name ?? "", description: plan?.description ?? "", fee: plan?.fee ?? "", fee_gst_rate: plan?.fee_gst_rate ? String(Number(plan.fee_gst_rate)) : "18",
      duration_days: plan?.duration_days ?? 365, discount_type: plan?.discount_type ?? "percentage", discount_value: plan?.discount_value ?? "0",
      max_discount_per_order: plan?.max_discount_per_order ?? "", status: plan?.status ?? "active",
      available_from: plan?.available_from ?? "", available_to: plan?.available_to ?? "", renewable: plan?.renewable ?? true,
      renewal_window_days: plan?.renewal_window_days ?? 30, rank: plan?.rank ?? 1,
      min_orders: plan?.eligibility?.min_orders ?? 0, min_lifetime_spend: plan?.eligibility?.min_lifetime_spend ?? "0",
      requires_phone: plan?.eligibility?.requires_phone ?? false, benefits: (plan?.benefits ?? []).join("\n"),
      badge_color: plan?.badge_color ?? "#1f7a5a", is_recommended: plan?.is_recommended ?? false, sort_order: plan?.sort_order ?? 0,
    },
  });
  const discountType = useWatch({ control, name: "discount_type" });
  const renewable = useWatch({ control, name: "renewable" });

  const submit = async (v) => {
    const payload = {
      name: v.name.trim(), description: v.description.trim() || null, fee: v.fee, fee_gst_rate: v.fee_gst_rate,
      duration_days: Number(v.duration_days), discount_type: v.discount_type, discount_value: v.discount_value || "0",
      max_discount_per_order: v.max_discount_per_order || null, status: v.status,
      available_from: v.available_from || null, available_to: v.available_to || null, renewable: v.renewable,
      renewal_window_days: Number(v.renewal_window_days) || 0, rank: Number(v.rank) || 1,
      eligibility: { min_orders: Number(v.min_orders) || 0, min_lifetime_spend: v.min_lifetime_spend || "0", requires_phone: v.requires_phone },
      benefits: v.benefits.split("\n").map((b) => b.trim()).filter(Boolean),
      badge_color: v.badge_color || null, is_recommended: v.is_recommended, sort_order: Number(v.sort_order) || 0,
    };
    try {
      const saved = editing ? await planAdminService.update(plan.id, payload) : await planAdminService.create(payload);
      toast.success(editing ? "Plan saved" : `Plan ${saved.name} created`);
      onSaved(saved);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <form onSubmit={(e) => { if (e.target !== e.currentTarget) return; handleSubmit(submit)(e); }} noValidate className="grid gap-6" aria-label="Plan details">
      <Card>
        <CardHeader>
          <CardTitle>Plan</CardTitle>
          <CardDescription>The fee includes GST. {plan && `${formatMoney(plan.fee)} = ${formatMoney(plan.fee_taxable)} + ${formatMoney(plan.fee_gst)} GST.`}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <FormField id="pl_name" label="Plan name" error={errors.name} {...register("name", { required: "Name is required", minLength: { value: 2, message: "Too short" } })} />
          <FormField id="pl_fee" label="Fee incl. GST (₹)" inputMode="decimal" error={errors.fee} {...register("fee", { required: "Enter the fee", pattern: MONEY })} />
          <FormField id="pl_gst" label="GST on fee" error={errors.fee_gst_rate}>
            <NativeSelect id="pl_gst" {...register("fee_gst_rate")}>
              {gstRates.map((r) => <option key={r} value={String(Number(r))}>{Number(r)}%</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="pl_days" label="Duration (days)" type="number" min={1} error={errors.duration_days}
            {...register("duration_days", { required: "Required", min: { value: 1, message: "At least 1 day" } })} />
          <FormField id="pl_rank" label="Rank" type="number" min={1} error={errors.rank} hint="Higher rank = higher tier. Customers can upgrade to a higher rank."
            {...register("rank", { required: "Required", min: { value: 1, message: "At least 1" } })} />
          <FormField id="pl_status" label="Status" error={errors.status}>
            <NativeSelect id="pl_status" {...register("status")}>
              <option value="active">Active (offered to customers)</option>
              <option value="inactive">Inactive (hidden)</option>
            </NativeSelect>
          </FormField>
          <FormField id="pl_desc" label="Description" className="sm:col-span-2 lg:col-span-3" error={errors.description}>
            <Textarea id="pl_desc" rows={2} {...register("description")} />
          </FormField>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Default member discount</CardTitle>
          <CardDescription>Applies to every product unless a category or product rule below says otherwise. Never takes a price below zero.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <FormField id="pl_dtype" label="Discount type" error={errors.discount_type}>
            <NativeSelect id="pl_dtype" {...register("discount_type")}>
              <option value="percentage">Percentage of sale value</option>
              <option value="fixed">Fixed amount per item (₹)</option>
            </NativeSelect>
          </FormField>
          <FormField id="pl_dval" label={discountType === "percentage" ? "Discount (%)" : "Discount per item (₹)"} inputMode="decimal" error={errors.discount_value}
            {...register("discount_value", { pattern: MONEY, validate: (v, all) => all.discount_type !== "percentage" || Number(v) <= 100 || "At most 100%" })} />
          <FormField id="pl_cap" label="Max saving per order (₹)" inputMode="decimal" hint="Leave empty for no cap." error={errors.max_discount_per_order}
            {...register("max_discount_per_order", { pattern: MONEY })} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Availability, renewal &amp; eligibility</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <FormField id="pl_from" label="Offered from" type="date" error={errors.available_from} {...register("available_from")} />
          <FormField id="pl_to" label="Offered until" type="date" error={errors.available_to}
            {...register("available_to", { validate: (v, all) => !v || !all.available_from || v >= all.available_from || "Must be after the start date" })} />
          <FormField id="pl_window" label="Renewal opens (days before end)" type="number" min={0} disabled={!renewable} error={errors.renewal_window_days}
            {...register("renewal_window_days")} />
          <SwitchRow control={control} name="renewable" id="pl_renewable" label="Renewable" hint="Members can renew before it ends." />
          <FormField id="pl_minorders" label="Minimum completed orders" type="number" min={0} error={errors.eligibility?.min_orders ?? errors.min_orders}
            hint="Checked once orders go live." {...register("min_orders")} />
          <FormField id="pl_minspend" label="Minimum lifetime spend (₹)" inputMode="decimal" error={errors.min_lifetime_spend} {...register("min_lifetime_spend", { pattern: MONEY })} />
          <SwitchRow control={control} name="requires_phone" id="pl_phone" label="Requires a mobile number" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>How it&apos;s shown</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <FormField id="pl_benefits" label="Benefits (one per line, up to 10)" className="sm:col-span-2 lg:col-span-3" error={errors.benefits}>
            <Textarea id="pl_benefits" rows={3} placeholder={"Free delivery over ₹499\nEarly access to sales"} {...register("benefits")} />
          </FormField>
          <FormField id="pl_color" label="Badge colour" type="color" className="h-10 p-1" error={errors.badge_color} {...register("badge_color")} />
          <FormField id="pl_sort" label="Sort order" type="number" min={0} error={errors.sort_order} {...register("sort_order")} />
          <SwitchRow control={control} name="is_recommended" id="pl_rec" label="Recommended" hint="Highlighted on the plans page." />
        </CardContent>
      </Card>

      <div className="flex justify-end">
        <Button type="submit" disabled={isSubmitting || (editing && !isDirty)}>
          {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save plan" : "Create plan"}
        </Button>
      </div>
    </form>
  );
}

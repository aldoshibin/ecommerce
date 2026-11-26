"use client";

import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { Loader2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { VariantPicker } from "@/components/admin/purchasing/VariantPicker";
import { FormField } from "@/components/shared/FormField";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { COUPON_TYPES, couponAdminService } from "@/services/pricing.service";

const MONEY = { value: /^\d+(\.\d{1,2})?$/, message: "Up to 2 decimals" };
const INT = { value: /^\d+$/, message: "Whole number" };

function SwitchRow({ control, name, label, hint }) {
  const id = `cp_${name}`;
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

function Chip({ children, onRemove, label }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full border bg-secondary px-2.5 py-0.5 text-xs">
      {children}
      <button type="button" aria-label={`Remove ${label}`} onClick={onRemove} className="rounded-full p-0.5 hover:bg-background"><X className="size-3" /></button>
    </span>
  );
}

/** Create / edit a voucher. Every rule is checked again by the API when a customer uses it. */
export function CouponForm({ coupon, tree, plans, onSaved }) {
  const editing = !!coupon;
  const [products, setProducts] = useState(coupon?.products ?? []);
  const {
    register, control, handleSubmit, setError, setValue,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      code: coupon?.code ?? "", description: coupon?.description ?? "", discount_type: coupon?.discount_type ?? "percentage",
      discount_value: coupon && coupon.discount_type !== "free_shipping" ? coupon.discount_value : "",
      max_discount: coupon?.max_discount ?? "", min_purchase: coupon?.min_purchase ?? "",
      starts_on: coupon?.starts_on ?? "", expires_on: coupon?.expires_on ?? "",
      usage_limit_total: coupon?.usage_limit_total ?? "", usage_limit_per_customer: coupon?.usage_limit_per_customer ?? "",
      first_order_only: coupon?.first_order_only ?? false, members_only: coupon?.members_only ?? false,
      combinable_with_membership: coupon?.combinable_with_membership ?? true, is_active: coupon?.is_active ?? true,
      show_to_customers: coupon?.show_to_customers ?? false,
      category_ids: (coupon?.categories ?? []).map((c) => String(c.id)), plan_ids: (coupon?.plans ?? []).map((p) => String(p.id)),
    },
  });
  const dtype = useWatch({ control, name: "discount_type" });
  const planIds = useWatch({ control, name: "plan_ids" });

  const submit = async (v) => {
    const payload = {
      code: v.code.trim(), description: v.description.trim() || null, discount_type: v.discount_type,
      discount_value: v.discount_type === "free_shipping" ? "0" : v.discount_value,
      max_discount: v.discount_type === "percentage" && v.max_discount ? v.max_discount : null,
      min_purchase: v.min_purchase || null, starts_on: v.starts_on || null, expires_on: v.expires_on || null,
      usage_limit_total: v.usage_limit_total ? Number(v.usage_limit_total) : null,
      usage_limit_per_customer: v.usage_limit_per_customer ? Number(v.usage_limit_per_customer) : null,
      first_order_only: v.first_order_only, members_only: v.members_only, combinable_with_membership: v.combinable_with_membership,
      is_active: v.is_active, show_to_customers: v.show_to_customers,
      product_ids: products.map((p) => p.id), category_ids: v.category_ids.map(Number), plan_ids: v.plan_ids.map(Number),
    };
    try {
      const saved = editing ? await couponAdminService.update(coupon.id, payload) : await couponAdminService.create(payload);
      toast.success(editing ? "Voucher saved" : `Voucher ${saved.code} created`);
      onSaved(saved);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <form onSubmit={(e) => { if (e.target !== e.currentTarget) return; handleSubmit(submit)(e); }} noValidate className="grid gap-6" aria-label="Voucher details">
      <Card>
        <CardHeader>
          <CardTitle>Voucher</CardTitle>
          <CardDescription>Discounts come off the sale value before GST, and never take an item below ₹0.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <FormField id="cp_code" label="Code" error={errors.code} hint={coupon?.used_count ? "Can't change after it has been used" : "Customers type this; not case-sensitive"}
            className="font-mono uppercase" readOnly={!!coupon?.used_count}
            {...register("code", { required: "Enter a code", pattern: { value: /^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$/, message: "3–30 letters, digits, - or _" } })} />
          <FormField id="cp_type" label="Type" error={errors.discount_type}>
            <NativeSelect id="cp_type" {...register("discount_type", { onChange: (e) => e.target.value === "free_shipping" && setValue("discount_value", "") })}>
              {COUPON_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </NativeSelect>
          </FormField>
          {dtype !== "free_shipping" && (
            <FormField id="cp_value" label={dtype === "percentage" ? "Discount (%)" : "Discount (₹)"} inputMode="decimal" error={errors.discount_value}
              {...register("discount_value", {
                required: "Enter the discount", pattern: MONEY,
                validate: (val, all) => Number(val) > 0 && (all.discount_type !== "percentage" || Number(val) <= 100) || (all.discount_type === "percentage" ? "More than 0 and at most 100" : "More than ₹0"),
              })} />
          )}
          {dtype === "percentage" && (
            <FormField id="cp_max" label="Maximum discount (₹)" inputMode="decimal" hint="Optional cap" error={errors.max_discount}
              {...register("max_discount", { pattern: MONEY })} />
          )}
          <FormField id="cp_min" label="Minimum purchase (₹)" inputMode="decimal" hint="Cart value after member discount, incl. GST" error={errors.min_purchase}
            {...register("min_purchase", { pattern: MONEY })} />
          <FormField id="cp_desc" label="Description (shown to customers)" className="sm:col-span-2 lg:col-span-3" error={errors.description}>
            <Textarea id="cp_desc" rows={2} {...register("description")} />
          </FormField>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Validity &amp; limits</CardTitle>
          <CardDescription>Dates are inclusive, in Indian time. Leave limits empty for unlimited.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <FormField id="cp_start" label="Start date" type="date" error={errors.starts_on} {...register("starts_on")} />
          <FormField id="cp_end" label="Expiry date" type="date" error={errors.expires_on}
            {...register("expires_on", { validate: (val, all) => !val || !all.starts_on || val >= all.starts_on || "On or after the start date" })} />
          <FormField id="cp_total" label="Total uses" inputMode="numeric" error={errors.usage_limit_total} {...register("usage_limit_total", { pattern: INT })} />
          <FormField id="cp_each" label="Uses per customer" inputMode="numeric" error={errors.usage_limit_per_customer}
            {...register("usage_limit_per_customer", { pattern: INT })} />
          <div className="grid gap-3 sm:col-span-2 lg:col-span-4 lg:grid-cols-3">
            <SwitchRow control={control} name="is_active" label="Active" />
            <SwitchRow control={control} name="first_order_only" label="First order only" />
            <SwitchRow control={control} name="show_to_customers" label="List in “My coupons”" hint="Otherwise customers need the code" />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Who and what it applies to</CardTitle>
          <CardDescription>Nothing selected = the whole cart. Choosing plans makes it members-only.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-5">
          <div className="grid gap-3 lg:grid-cols-2">
            <SwitchRow control={control} name="members_only" label="Members only" hint={planIds.length ? "Set by the plans below" : undefined} />
            <SwitchRow control={control} name="combinable_with_membership" label="Can combine with membership discount"
              hint="If not, the store's stacking rule decides (Settings → Pricing)" />
          </div>

          <div className="grid gap-2">
            <p className="text-sm font-medium">Products</p>
            {products.length > 0 && (
              <div className="flex flex-wrap gap-1.5" aria-label="Selected products">
                {products.map((p) => <Chip key={p.id} label={p.name} onRemove={() => setProducts((l) => l.filter((x) => x.id !== p.id))}>{p.name}</Chip>)}
              </div>
            )}
            <VariantPicker label="Add product to voucher" placeholder="Search product…"
              onSelect={(v) => setProducts((l) => l.some((p) => p.id === v.product_id) ? l : [...l, { id: v.product_id, name: v.label.split(" – ")[0] }])} />
            {errors.product_ids && <p className="text-sm text-destructive">{errors.product_ids.message}</p>}
          </div>

          <fieldset className="grid gap-2">
            <legend className="mb-2 text-sm font-medium">Categories</legend>
            <div className="grid max-h-64 gap-x-6 gap-y-1.5 overflow-y-auto rounded-md border p-3 sm:grid-cols-2 lg:grid-cols-3">
              {tree.flatMap((c) => [c, ...(c.children ?? []).map((s) => ({ ...s, parentName: c.name }))]).map((c) => (
                <label key={c.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" value={String(c.id)} className="size-4 accent-[var(--primary)]" {...register("category_ids")} />
                  {c.parentName ? <span><span className="text-muted-foreground">{c.parentName} › </span>{c.name}</span> : <span className="font-medium">{c.name}</span>}
                </label>
              ))}
            </div>
            {errors.category_ids && <p className="text-sm text-destructive">{errors.category_ids.message}</p>}
          </fieldset>

          {plans && (
            <fieldset className="grid gap-2">
              <legend className="mb-2 text-sm font-medium">Membership plans</legend>
              {plans.length === 0 ? <p className="text-sm text-muted-foreground">No membership plans yet.</p> : (
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  {plans.map((p) => (
                    <label key={p.id} className="flex items-center gap-2 text-sm">
                      <input type="checkbox" value={String(p.id)} className="size-4 accent-[var(--primary)]" {...register("plan_ids")} />
                      {p.name}{p.status !== "active" && <span className="text-xs text-muted-foreground">(inactive)</span>}
                    </label>
                  ))}
                </div>
              )}
              {errors.plan_ids && <p className="text-sm text-destructive">{errors.plan_ids.message}</p>}
            </fieldset>
          )}
        </CardContent>
      </Card>

      <div className="flex justify-end">
        <Button type="submit" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save voucher" : "Create voucher"}</Button>
      </div>
    </form>
  );
}

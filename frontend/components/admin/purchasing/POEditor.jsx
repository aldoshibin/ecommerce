"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { ArrowLeft, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/shared/FormField";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { productService } from "@/services/catalog.service";
import { purchaseService, supplierService } from "@/services/purchasing.service";
import { VariantPicker } from "./VariantPicker";

const MONEY_RE = /^\d+(\.\d{1,2})?$/;
const QTY_RE = /^\d+(\.\d{1,3})?$/;
const today = () => new Date().toLocaleDateString("en-CA");

function toPayload(v) {
  return {
    supplier_id: Number(v.supplier_id), order_date: v.order_date || null, expected_date: v.expected_date || null, notes: v.notes || null,
    items: v.items.map((i) => ({ variant_id: i.variant_id, quantity: i.quantity, unit_cost: i.unit_cost, discount: i.discount || "0", gst_rate: i.gst_rate })),
  };
}

/** Totals panel: asks the server to calculate (never the browser), 400 ms after typing stops. */
function Totals({ control }) {
  const values = useWatch({ control });
  const ok = values.supplier_id && values.items?.length && values.items.every((i) => QTY_RE.test(i.quantity) && Number(i.quantity) > 0
    && MONEY_RE.test(i.unit_cost) && (!i.discount || MONEY_RE.test(i.discount)));
  const key = ok ? JSON.stringify(toPayload(values)) : null;
  const [debounced, setDebounced] = useState(key);
  useEffect(() => { const t = setTimeout(() => setDebounced(key), 400); return () => clearTimeout(t); }, [key]);
  const fetcher = useCallback(() => purchaseService.preview(JSON.parse(debounced)), [debounced]);
  const { data, error } = useApiQuery(fetcher, { enabled: !!debounced });

  if (!ok) return <p className="text-sm text-muted-foreground">Choose a supplier and add items to see totals.</p>;
  if (error) return <p className="text-sm text-destructive">{error}</p>;
  if (!data) return <Skeleton className="h-40" />;
  const rows = [["Subtotal", data.subtotal], ["Discount", `-${data.discount_total}`], ["Taxable value", data.taxable_value],
    ...(data.is_interstate ? [["IGST", data.igst]] : [["CGST", data.cgst], ["SGST", data.sgst]])];
  return (
    <div data-testid="po-totals">
      <dl className="grid gap-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between"><dt className="text-muted-foreground">{k}</dt><dd className="tabular">{formatMoney(v)}</dd></div>
        ))}
        <div className="mt-1 flex justify-between border-t pt-2 text-base font-semibold"><dt>Total</dt><dd className="tabular" data-testid="po-total">{formatMoney(data.total)}</dd></div>
      </dl>
      <p className="mt-2 text-xs text-muted-foreground">{data.is_interstate ? "Inter-state supplier: IGST applies." : "Same state: CGST + SGST apply."}</p>
    </div>
  );
}

export function POEditor({ po, defaultSupplierId, onSaved, actions }) {
  const router = useRouter();
  const { data: suppliers } = useApiQuery(supplierService.active);
  const { data: options } = useApiQuery(productService.options);
  const {
    register, control, handleSubmit, setError,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: po
      ? {
          supplier_id: String(po.supplier.id), order_date: po.order_date, expected_date: po.expected_date ?? "", notes: po.notes ?? "",
          items: po.items.map((i) => ({ variant_id: i.variant_id, label: `${i.product_name}${i.variant_name ? ` – ${i.variant_name}` : ""}`, sku: i.sku,
            unit: i.unit, quantity: String(Number(i.quantity_ordered)), unit_cost: i.unit_cost, discount: i.discount === "0.00" ? "" : i.discount, gst_rate: String(Number(i.gst_rate)) })),
        }
      : { supplier_id: defaultSupplierId ? String(defaultSupplierId) : "", order_date: today(), expected_date: "", notes: "", items: [] },
  });
  const { fields, append, remove } = useFieldArray({ control, name: "items" });
  const itemIds = useWatch({ control, name: "items" })?.map((i) => i.variant_id) ?? [];

  const submit = async (v) => {
    if (!v.items.length) return toast.error("Add at least one item");
    try {
      const saved = po ? await purchaseService.update(po.id, toPayload(v)) : await purchaseService.create(toPayload(v));
      toast.success(po ? "Purchase order saved" : `Draft ${saved.po_number} created`);
      if (po) onSaved(saved);
      else router.replace(`/admin/purchases/${saved.id}`);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  if (!suppliers || !options) return <Skeleton className="h-96" />;
  return (
    <form noValidate aria-label="Purchase order form" onSubmit={(e) => { if (e.target !== e.currentTarget) return; handleSubmit(submit)(e); }}>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-1"><Link href="/admin/purchases"><ArrowLeft /> Purchase orders</Link></Button>
          <h1 className="text-2xl font-semibold tracking-tight">{po ? po.po_number : "New purchase order"}</h1>
          {po && <p className="text-sm text-muted-foreground">Draft · edit freely until you place the order</p>}
        </div>
        <div className="flex gap-2">
          {actions}
          <Button type="submit" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} {po ? "Save draft" : "Create draft"}</Button>
        </div>
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="grid gap-6">
          <Card>
            <CardHeader><CardTitle>Supplier & dates</CardTitle></CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <FormField id="po_supplier" label="Supplier" className="sm:col-span-3" error={errors.supplier_id}>
                <NativeSelect id="po_supplier" aria-invalid={!!errors.supplier_id} {...register("supplier_id", { required: "Choose a supplier" })}>
                  <option value="">Select supplier</option>
                  {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.code})</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="po_date" label="Order date" type="date" error={errors.order_date} {...register("order_date")} />
              <FormField id="po_expected" label="Expected delivery" type="date" error={errors.expected_date} {...register("expected_date")} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Items</CardTitle>
              <CardDescription>Costs are per unit, before GST.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <VariantPicker label="Add product to order" exclude={itemIds}
                onSelect={(r) => append({ variant_id: r.variant_id, label: r.label, sku: r.sku, unit: r.unit, quantity: "1",
                  unit_cost: r.last_cost ?? "", discount: "", gst_rate: String(Number(r.gst_rate)) })} />
              {fields.length > 0 && (
                <div className="-mx-6">
                  <Table aria-label="Order items">
                    <TableHeader><TableRow className="hover:bg-transparent">
                      <TableHead className="pl-6">Product</TableHead><TableHead className="w-28">Qty</TableHead>
                      <TableHead className="w-32">Unit cost ₹</TableHead><TableHead className="w-28">Discount ₹</TableHead>
                      <TableHead className="w-24">GST</TableHead><TableHead className="pr-6" />
                    </TableRow></TableHeader>
                    <TableBody>
                      {fields.map((f, i) => {
                        const e = errors.items?.[i] ?? {};
                        const rates = [...new Set([...options.gst_rates, f.gst_rate])];
                        return (
                          <TableRow key={f.id} className="align-top">
                            <TableCell className="pl-6">
                              <p className="font-medium">{f.label}</p>
                              <p className="font-mono text-xs text-muted-foreground">{f.sku}</p>
                              {e.variant_id && <p className="text-xs text-destructive">{e.variant_id.message}</p>}
                            </TableCell>
                            <TableCell>
                              <Input aria-label={`Quantity for ${f.sku}`} inputMode="decimal" aria-invalid={!!e.quantity}
                                {...register(`items.${i}.quantity`, { required: "Required", pattern: { value: QTY_RE, message: "Invalid" } })} />
                              <p className="mt-1 text-xs text-muted-foreground">{f.unit}</p>
                              {e.quantity && <p className="text-xs text-destructive">{e.quantity.message}</p>}
                            </TableCell>
                            <TableCell>
                              <Input aria-label={`Unit cost for ${f.sku}`} inputMode="decimal" aria-invalid={!!e.unit_cost}
                                {...register(`items.${i}.unit_cost`, { required: "Required", pattern: { value: MONEY_RE, message: "Invalid" } })} />
                              {e.unit_cost && <p className="text-xs text-destructive">{e.unit_cost.message}</p>}
                            </TableCell>
                            <TableCell>
                              <Input aria-label={`Discount for ${f.sku}`} inputMode="decimal" placeholder="0" aria-invalid={!!e.discount}
                                {...register(`items.${i}.discount`, { pattern: { value: MONEY_RE, message: "Invalid" } })} />
                              {e.discount && <p className="text-xs text-destructive">{e.discount.message}</p>}
                            </TableCell>
                            <TableCell>
                              <NativeSelect aria-label={`GST rate for ${f.sku}`} {...register(`items.${i}.gst_rate`)}>
                                {rates.map((r) => <option key={r} value={r}>{r}%</option>)}
                              </NativeSelect>
                            </TableCell>
                            <TableCell className="pr-6">
                              <Button type="button" size="icon" variant="ghost" aria-label={`Remove ${f.sku}`} onClick={() => remove(i)}><Trash2 /></Button>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
              {errors.items?.message && <p className="text-sm text-destructive">{errors.items.message}</p>}
            </CardContent>
          </Card>
          <FormField id="po_notes" label="Notes for the supplier (optional)" error={errors.notes}>
            <Textarea id="po_notes" rows={2} {...register("notes")} />
          </FormField>
        </div>
        <Card className="lg:sticky lg:top-24">
          <CardHeader><CardTitle>Totals</CardTitle><CardDescription>Calculated by the server</CardDescription></CardHeader>
          <CardContent><Totals control={control} /></CardContent>
        </Card>
      </div>
    </form>
  );
}

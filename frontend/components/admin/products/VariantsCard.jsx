"use client";

import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { FormField } from "@/components/shared/FormField";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { formatMoney, formatQty } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { productService } from "@/services/catalog.service";
import { AttributeRows } from "./AttributeRows";
import { attrsToRows, nullify, rowsToAttrs } from "./constants";
import { PricePreview } from "./PricePreview";

const MONEY = { pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Up to 2 decimals" } };

function VariantDialog({ product, variant, onClose, onChanged }) {
  const editing = !!variant;
  const canViewCost = product.can_view_cost;
  const {
    register, control, handleSubmit, setError,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      sku: variant?.sku ?? "", barcode: variant?.barcode ?? "", name: variant?.name ?? "",
      attrs: variant ? attrsToRows(variant.attributes) : [{ key: "", value: "" }],
      sale_value: variant?.price?.sale_value ?? "", mrp: variant?.price?.mrp ?? "",
      purchase_cost: variant?.price?.purchase_cost ?? "", opening_stock: "0", is_active: variant?.is_active ?? true, price_note: "",
    },
  });
  const [sale, mrp, cost] = useWatch({ control, name: ["sale_value", "mrp", "purchase_cost"] });

  const submit = async (v) => {
    const payload = {
      sku: v.sku, barcode: nullify(v.barcode), name: nullify(v.name), attributes: rowsToAttrs(v.attrs),
      sale_value: v.sale_value, mrp: v.mrp, is_active: v.is_active,
    };
    if (canViewCost && v.purchase_cost !== "") payload.purchase_cost = v.purchase_cost;
    try {
      const updated = editing
        ? await productService.updateVariant(product.id, variant.id, { ...payload, price_note: nullify(v.price_note) })
        : await productService.addVariant(product.id, { ...payload, opening_stock: v.opening_stock || "0" });
      toast.success(editing ? "Variant updated" : "Variant added");
      onChanged(updated);
      onClose();
    } catch (err) {
      for (const fe of err?.response?.data?.errors ?? []) {
        if (fe.field === "attributes") setError("attrs", { message: fe.message });
      }
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader><DialogTitle>{editing ? `Edit ${variant.sku}` : "Add variant"}</DialogTitle></DialogHeader>
        <form id="variant-form" onSubmit={(ev) => { ev.stopPropagation(); handleSubmit(submit)(ev); }} noValidate className="grid gap-5 md:grid-cols-[minmax(0,1fr)_280px]">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="grid gap-2 sm:col-span-2">
              <Label>Attributes</Label>
              <AttributeRows control={control} register={register} name="attrs" error={errors.attrs} />
            </div>
            <FormField id="vd_name" label="Variant label" error={errors.name} {...register("name")} />
            <FormField id="vd_sku" label="SKU" error={errors.sku} {...register("sku", { required: "SKU is required" })} />
            <FormField id="vd_barcode" label="Barcode" error={errors.barcode} {...register("barcode")} />
            <FormField id="vd_mrp" label="MRP (₹)" inputMode="decimal" error={errors.mrp} {...register("mrp", { required: "Required", ...MONEY })} />
            <FormField id="vd_sale" label="Sale value (₹)" inputMode="decimal" error={errors.sale_value} {...register("sale_value", { required: "Required", ...MONEY })} />
            {canViewCost && <FormField id="vd_cost" label="Purchase cost (₹)" inputMode="decimal" error={errors.purchase_cost} {...register("purchase_cost", MONEY)} />}
            {editing ? (
              <FormField id="vd_note" label="Reason for price change (optional)" className="sm:col-span-2" error={errors.price_note} {...register("price_note")} />
            ) : (
              <FormField id="vd_stock" label="Opening stock" inputMode="decimal" error={errors.opening_stock} {...register("opening_stock")} />
            )}
            <div className="flex items-center justify-between rounded-md border px-3 py-2 sm:col-span-2">
              <Label htmlFor="vd_active">Active</Label>
              <Controller control={control} name="is_active" render={({ field }) => <Switch id="vd_active" checked={field.value} onCheckedChange={field.onChange} />} />
            </div>
          </div>
          <PricePreview sale_value={sale} mrp={mrp} gst_rate={product.gst_rate} price_includes_gst={product.price_includes_gst} purchase_cost={canViewCost ? cost : undefined} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="variant-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save variant" : "Add variant"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function VariantsCard({ product, onChanged }) {
  const [dialog, setDialog] = useState(null); // { variant? }
  const [toDelete, setToDelete] = useState(null);

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="grid gap-1.5">
          <CardTitle>Variants</CardTitle>
          <CardDescription>Price changes are kept in the price history below.</CardDescription>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={() => setDialog({})}><Plus /> Add variant</Button>
      </CardHeader>
      <CardContent className="px-0">
        <Table aria-label="Variants">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="pl-6">Variant</TableHead>
              <TableHead>SKU</TableHead>
              <TableHead>Sale / MRP</TableHead>
              {product.can_view_cost && <TableHead>Cost</TableHead>}
              <TableHead>Stock</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="pr-6"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {product.variants.map((v) => (
              <TableRow key={v.id}>
                <TableCell className="pl-6">
                  <p className="font-medium">{v.name || Object.values(v.attributes).join(" / ") || "Default"}</p>
                  <p className="text-xs text-muted-foreground">{Object.entries(v.attributes).map(([k, val]) => `${k}: ${val}`).join(" · ")}</p>
                </TableCell>
                <TableCell className="font-mono text-xs">{v.sku}</TableCell>
                <TableCell className="tabular whitespace-nowrap">
                  {formatMoney(v.price?.sale_value)} <span className="text-xs text-muted-foreground line-through">{formatMoney(v.price?.mrp)}</span>
                </TableCell>
                {product.can_view_cost && <TableCell className="tabular">{formatMoney(v.price?.purchase_cost)}</TableCell>}
                <TableCell className="tabular">{formatQty(v.stock.available)}</TableCell>
                <TableCell><ActiveBadge active={v.is_active} /></TableCell>
                <TableCell className="pr-6 text-right whitespace-nowrap">
                  <Button type="button" size="icon" variant="ghost" aria-label={`Edit variant ${v.sku}`} onClick={() => setDialog({ variant: v })}><Pencil /></Button>
                  <Button type="button" size="icon" variant="ghost" className="text-destructive hover:text-destructive" aria-label={`Delete variant ${v.sku}`}
                    disabled={product.variants.length === 1} onClick={() => setToDelete(v)}><Trash2 /></Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
      {dialog && <VariantDialog key={dialog.variant?.id ?? "new"} product={product} variant={dialog.variant} onClose={() => setDialog(null)} onChanged={onChanged} />}
      <ConfirmDialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)} destructive title={`Delete variant ${toDelete?.sku}?`}
        description="Its SKU stays reserved. Variants with stock can't be deleted." confirmLabel="Delete"
        onConfirm={async () => {
          try { onChanged(await productService.removeVariant(product.id, toDelete.id)); toast.success("Variant deleted"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </Card>
  );
}

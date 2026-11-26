"use client";

import { useState } from "react";
import { Loader2, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { VariantPicker } from "@/components/admin/purchasing/VariantPicker";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { discountLabel, planAdminService } from "@/services/membership.service";

function fieldError(err) {
  return err?.response?.data?.errors?.[0]?.message ?? apiErrorMessage(err);
}

function RulesTable({ label, rows, renderTarget, onRemove }) {
  if (!rows.length) return <p className="px-6 pb-2 text-sm text-muted-foreground">No rules yet.</p>;
  return (
    <Table aria-label={label}>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="pl-6">Applies to</TableHead>
          <TableHead>Member discount</TableHead>
          <TableHead className="w-12 pr-6"><span className="sr-only">Remove</span></TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.id}>
            <TableCell className="pl-6">{renderTarget(r)}</TableCell>
            <TableCell>{discountLabel(r.discount_type, r.discount_value)}</TableCell>
            <TableCell className="pr-6">
              <Button size="icon" variant="ghost" aria-label={`Remove rule for ${r.category_name ?? r.sku}`} onClick={() => onRemove(r)}><Trash2 /></Button>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function useRemove(plan, kind, onChanged) {
  return async (r) => {
    try {
      onChanged(await planAdminService.removeRule(plan.id, kind, r.id));
      toast.success("Rule removed");
    } catch (err) {
      toast.error(apiErrorMessage(err));
    }
  };
}

export function CategoryRulesCard({ plan, tree, onChanged }) {
  const options = tree.flatMap((c) => [{ id: c.id, label: c.name }, ...(c.children ?? []).map((s) => ({ id: s.id, label: `${c.name} › ${s.name}` }))]);
  const [form, setForm] = useState({ category_id: "", discount_type: "percentage", discount_value: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const remove = useRemove(plan, "category", onChanged);

  const save = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!form.category_id || !form.discount_value) return setError("Choose a category and enter a discount");
    setBusy(true);
    setError(null);
    try {
      onChanged(await planAdminService.setCategoryRule(plan.id, { ...form, category_id: Number(form.category_id) }));
      toast.success("Category rule saved");
      setForm((f) => ({ ...f, category_id: "", discount_value: "" }));
    } catch (err) {
      setError(fieldError(err));
    } finally {
      setBusy(false);
    }
    return undefined;
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Category rules</CardTitle>
        <CardDescription>Override the default discount for a category. A subcategory rule beats its category&apos;s rule.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 px-0">
        <RulesTable label="Category rules" rows={plan.category_rules} renderTarget={(r) => r.category_name} onRemove={remove} />
        <form onSubmit={save} noValidate className="grid gap-3 border-t px-6 pt-4 sm:grid-cols-[2fr_1.4fr_1fr_auto] sm:items-end" aria-label="Add category rule">
          <div className="grid gap-1.5">
            <Label htmlFor="cr_cat">Category</Label>
            <NativeSelect id="cr_cat" value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
              <option value="">Select category</option>
              {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </NativeSelect>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="cr_type">Type</Label>
            <NativeSelect id="cr_type" value={form.discount_type} onChange={(e) => setForm({ ...form, discount_type: e.target.value })}>
              <option value="percentage">Percentage</option>
              <option value="fixed">Fixed ₹ per item</option>
            </NativeSelect>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="cr_val">{form.discount_type === "percentage" ? "%" : "₹"}</Label>
            <Input id="cr_val" inputMode="decimal" value={form.discount_value} onChange={(e) => setForm({ ...form, discount_value: e.target.value })} />
          </div>
          <Button type="submit" disabled={busy}>{busy && <Loader2 className="animate-spin" />} Save rule</Button>
          {error && <p className="text-sm text-destructive sm:col-span-4" role="alert">{error}</p>}
        </form>
      </CardContent>
    </Card>
  );
}

export function ProductRulesCard({ plan, onChanged }) {
  const [picked, setPicked] = useState(null);
  const [form, setForm] = useState({ discount_type: "price", discount_value: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const remove = useRemove(plan, "product", onChanged);

  const save = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!picked || !form.discount_value) return setError("Pick a product and enter a value");
    setBusy(true);
    setError(null);
    try {
      onChanged(await planAdminService.setProductRule(plan.id, { variant_id: picked.variant_id, ...form }));
      toast.success("Product rule saved");
      setPicked(null);
      setForm({ discount_type: "price", discount_value: "" });
    } catch (err) {
      setError(fieldError(err));
    } finally {
      setBusy(false);
    }
    return undefined;
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Product rules</CardTitle>
        <CardDescription>The most specific rule: a member price or discount for one SKU. Beats category rules and the default.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 px-0">
        <RulesTable label="Product rules" rows={plan.product_rules} onRemove={remove}
          renderTarget={(r) => (
            <div>
              <p className="font-medium">{r.label}</p>
              <p className="text-xs text-muted-foreground"><span className="font-mono">{r.sku}</span> · sale value {formatMoney(r.sale_value)}</p>
            </div>
          )} />
        <form onSubmit={save} noValidate className="grid gap-3 border-t px-6 pt-4" aria-label="Add product rule">
          {picked ? (
            <div className="flex items-center justify-between rounded-md border bg-muted/30 px-3 py-2 text-sm">
              <span><span className="font-medium">{picked.label}</span> <span className="font-mono text-xs text-muted-foreground">{picked.sku}</span></span>
              <Button type="button" size="icon" variant="ghost" aria-label="Choose another product" onClick={() => setPicked(null)}><X /></Button>
            </div>
          ) : (
            <VariantPicker label="Product for rule" placeholder="Search product or SKU…" onSelect={setPicked}
              exclude={plan.product_rules.map((r) => r.variant_id)} />
          )}
          <div className="grid gap-3 sm:grid-cols-[1.4fr_1fr_auto] sm:items-end">
            <div className="grid gap-1.5">
              <Label htmlFor="pr_type">Type</Label>
              <NativeSelect id="pr_type" value={form.discount_type} onChange={(e) => setForm({ ...form, discount_type: e.target.value })}>
                <option value="price">Member sale value (₹)</option>
                <option value="percentage">Percentage off</option>
                <option value="fixed">Fixed ₹ off</option>
              </NativeSelect>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="pr_val">{form.discount_type === "percentage" ? "%" : "₹"}</Label>
              <Input id="pr_val" inputMode="decimal" value={form.discount_value} onChange={(e) => setForm({ ...form, discount_value: e.target.value })} />
            </div>
            <Button type="submit" disabled={busy}>{busy && <Loader2 className="animate-spin" />} Save rule</Button>
          </div>
          {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
        </form>
      </CardContent>
    </Card>
  );
}

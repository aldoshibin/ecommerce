"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Controller, useFieldArray, useForm, useWatch } from "react-hook-form";
import { ArrowLeft, Loader2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/shared/FormField";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatQty } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { brandService, categoryService, productService } from "@/services/catalog.service";
import { AttributeRows } from "./AttributeRows";
import { attrsToRows, nullify, rowsToAttrs, STOCK_LABEL, STOCK_TONE } from "./constants";
import { ImagesCard } from "./ImagesCard";
import { MemberPricesCard } from "./MemberPricesCard";
import { PriceHistoryCard } from "./PriceHistoryCard";
import { PricePreview } from "./PricePreview";
import { VariantsCard } from "./VariantsCard";

const MONEY = { pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Use a number with up to 2 decimals" } };
const QTY = { pattern: { value: /^\d+(\.\d{1,3})?$/, message: "Use a number with up to 3 decimals" } };
const PRODUCT_FIELDS = ["name", "product_code", "category_id", "subcategory_id", "brand_id", "description", "hsn_code", "gst_rate",
  "price_includes_gst", "unit", "weight_grams", "length_mm", "width_mm", "height_mm", "status", "is_featured", "is_returnable", "min_stock"];

const emptyVariant = (attrs = []) => ({ id: null, sku: "", barcode: "", name: "", attrs, sale_value: "", mrp: "", purchase_cost: "", opening_stock: "0", is_active: true });

function toForm(p, options) {
  if (!p) {
    return {
      name: "", product_code: "", category_id: "", subcategory_id: "", brand_id: "", description: "", hsn_code: "", gst_rate: "",
      price_includes_gst: options.default_price_includes_gst, unit: options.units[0] ?? "pcs", weight_grams: "", length_mm: "",
      width_mm: "", height_mm: "", status: "draft", is_featured: false, is_returnable: true, min_stock: String(options.low_stock_default ?? 0),
      has_variants: false, variants: [emptyVariant()],
    };
  }
  const str = (v) => (v == null ? "" : String(v));
  const num = (v) => (v == null ? "" : String(Number(v)));
  return {
    name: p.name, product_code: str(p.product_code), category_id: str(p.category?.id), subcategory_id: str(p.subcategory?.id),
    brand_id: str(p.brand?.id), description: str(p.description), hsn_code: p.hsn_code, gst_rate: num(p.gst_rate),
    price_includes_gst: p.price_includes_gst, unit: p.unit, weight_grams: num(p.weight_grams), length_mm: num(p.length_mm),
    width_mm: num(p.width_mm), height_mm: num(p.height_mm), status: p.status, is_featured: p.is_featured, is_returnable: p.is_returnable ?? true, min_stock: num(p.min_stock),
    has_variants: p.has_variants,
    variants: p.variants.map((v) => ({
      id: v.id, sku: v.sku, barcode: str(v.barcode), name: str(v.name), attrs: attrsToRows(v.attributes),
      sale_value: v.price?.sale_value ?? "", mrp: v.price?.mrp ?? "", purchase_cost: v.price?.purchase_cost ?? "",
      opening_stock: "0", is_active: v.is_active,
    })),
  };
}

function productPayload(v) {
  const out = {};
  for (const k of PRODUCT_FIELDS) out[k] = v[k];
  for (const k of ["product_code", "description", "weight_grams", "length_mm", "width_mm", "height_mm", "min_stock"]) out[k] = nullify(out[k]);
  out.category_id = Number(v.category_id);
  out.subcategory_id = v.subcategory_id ? Number(v.subcategory_id) : null;
  out.brand_id = v.brand_id ? Number(v.brand_id) : null;
  return out;
}

function variantPayload(v, canViewCost, { includeStock }) {
  const out = {
    sku: v.sku, barcode: nullify(v.barcode), name: nullify(v.name), attributes: rowsToAttrs(v.attrs),
    sale_value: v.sale_value, mrp: v.mrp, is_active: v.is_active,
  };
  if (canViewCost && v.purchase_cost !== "") out.purchase_cost = v.purchase_cost;
  if (includeStock) out.opening_stock = v.opening_stock || "0";
  return out;
}

/** Pricing + stock fields for one variant (used for simple products and each variant of a new product). */
function VariantPricingFields({ index, register, control, errors, canViewCost, isNew, gstRate, includesGst, showAttrs, unit }) {
  const e = errors?.variants?.[index] ?? {};
  const v = useWatch({ control, name: `variants.${index}` });
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="grid gap-4 sm:grid-cols-2">
        {showAttrs && (
          <>
            <FormField id={`v${index}_name`} label="Variant label" placeholder="e.g. 1 kg pack" error={e.name} {...register(`variants.${index}.name`)} />
            <div className="grid gap-2 sm:col-span-2">
              <Label>Attributes</Label>
              <AttributeRows control={control} register={register} name={`variants.${index}.attrs`} error={e.attributes} />
            </div>
          </>
        )}
        <FormField id={`v${index}_sku`} label="SKU" className="font-mono" error={e.sku}
          {...register(`variants.${index}.sku`, { required: "SKU is required", pattern: { value: /^[A-Za-z0-9][A-Za-z0-9._\-/]{1,63}$/, message: "2–64 letters, numbers, . _ - /" } })} />
        <FormField id={`v${index}_barcode`} label="Barcode (EAN/UPC)" inputMode="numeric" error={e.barcode} {...register(`variants.${index}.barcode`)} />
        <FormField id={`v${index}_mrp`} label="MRP (₹)" inputMode="decimal" hint="Printed maximum retail price" error={e.mrp}
          {...register(`variants.${index}.mrp`, { required: "MRP is required", ...MONEY })} />
        <FormField id={`v${index}_sale`} label="Sale value (₹)" inputMode="decimal" hint={includesGst ? "Includes GST" : "GST is added on top"} error={e.sale_value}
          {...register(`variants.${index}.sale_value`, { required: "Sale value is required", ...MONEY })} />
        {canViewCost && (
          <FormField id={`v${index}_cost`} label="Purchase cost (₹)" inputMode="decimal" hint="Internal, ex-GST. Only visible to authorised staff." error={e.purchase_cost}
            {...register(`variants.${index}.purchase_cost`, MONEY)} />
        )}
        {isNew && (
          <FormField id={`v${index}_stock`} label={`Opening stock (${unit})`} inputMode="decimal" error={e.opening_stock}
            {...register(`variants.${index}.opening_stock`, QTY)} />
        )}
      </div>
      <PricePreview sale_value={v?.sale_value} mrp={v?.mrp} gst_rate={gstRate} price_includes_gst={includesGst} purchase_cost={canViewCost ? v?.purchase_cost : undefined} />
    </div>
  );
}

export function ProductEditor({ product, revision = 0, onChanged }) {
  const { data: options } = useApiQuery(productService.options);
  const { data: tree } = useApiQuery(categoryService.tree);
  const { data: brands } = useApiQuery(brandService.all);
  if (!options || !tree || !brands) {
    return (
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Skeleton className="h-[600px]" />
        <Skeleton className="h-72" />
      </div>
    );
  }
  return <EditorForm key={product ? `rev-${revision}` : "new"} product={product} revision={revision} options={options} tree={tree} brands={brands} onChanged={onChanged} />;
}

function EditorForm({ product, revision, options, tree, brands, onChanged }) {
  const router = useRouter();
  const isNew = !product;
  const { hasPermission } = useAuth();
  // Purchase cost is only shown to (and accepted from) staff with products.view_cost.
  const canViewCost = isNew ? hasPermission("products.view_cost") : product.can_view_cost;
  const defaults = useMemo(() => toForm(product, options), [product, options]);
  const {
    register, control, handleSubmit, setError, setValue, getValues,
    formState: { errors, isSubmitting, dirtyFields },
  } = useForm({ defaultValues: defaults });
  const { fields, append, remove } = useFieldArray({ control, name: "variants" });
  const [categoryId, hasVariants, gstRate, includesGst, unit] = useWatch({ control, name: ["category_id", "has_variants", "gst_rate", "price_includes_gst", "unit"] });
  const subcategories = tree.find((c) => String(c.id) === String(categoryId))?.children ?? [];

  const onCategoryChange = (e) => {
    const id = e.target.value;
    setValue("category_id", id, { shouldDirty: true });
    setValue("subcategory_id", "", { shouldDirty: true });
    const cat = tree.find((c) => String(c.id) === id);
    // pre-fill tax defaults from the category, without overwriting what was typed
    if (cat?.default_gst_rate && !getValues("gst_rate")) setValue("gst_rate", String(Number(cat.default_gst_rate)), { shouldDirty: true });
    if (cat?.default_hsn && !getValues("hsn_code")) setValue("hsn_code", cat.default_hsn, { shouldDirty: true });
  };

  const toggleVariants = (on) => {
    setValue("has_variants", on, { shouldDirty: true });
    if (on && fields.length === 1) setValue("variants.0.attrs", [{ key: "", value: "" }]);
  };

  const submit = async (v) => {
    try {
      if (isNew) {
        const created = await productService.create({
          ...productPayload(v), has_variants: v.has_variants,
          variants: v.variants.map((x) => variantPayload(x, canViewCost, { includeStock: true })),
        });
        toast.success("Product created. Add images below.");
        router.replace(`/admin/products/${created.id}`);
        return;
      }
      let latest = await productService.update(product.id, productPayload(v));
      if (!product.has_variants && dirtyFields.variants?.[0]) {
        const vp = variantPayload(v.variants[0], canViewCost, { includeStock: false });
        delete vp.attributes;
        try {
          latest = await productService.updateVariant(product.id, product.variants[0].id, vp);
        } catch (err) {
          for (const fe of err?.response?.data?.errors ?? []) setError(`variants.0.${fe.field}`, { message: fe.message });
          if (!err?.response?.data?.errors) toast.error(apiErrorMessage(err));
          return;
        }
      }
      toast.success("Product saved");
      onChanged(latest);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  const e = errors;
  return (
    <form
      noValidate
      aria-label="Product form"
      onSubmit={(ev) => {
        // Dialogs (e.g. "Add variant") render in portals, but React still bubbles their submit
        // events up to this form. Only handle submits that come from this form itself.
        if (ev.target !== ev.currentTarget) return;
        handleSubmit(submit)(ev);
      }}
    >
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-1">
            <Link href="/admin/products"><ArrowLeft /> Products</Link>
          </Button>
          <h1 className="text-2xl font-semibold tracking-tight">{isNew ? "New product" : product.name}</h1>
          {!isNew && (
            <p className="mt-1 flex items-center gap-2 text-sm text-muted-foreground">
              <span className="font-mono">{product.sku}</span>·
              <StatusBadge tone={STOCK_TONE[product.stock_status]}>{STOCK_LABEL[product.stock_status]} · {formatQty(product.stock_available)} {product.unit}</StatusBadge>
            </p>
          )}
        </div>
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting && <Loader2 className="animate-spin" />} {isNew ? "Create product" : "Save changes"}
        </Button>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="grid gap-6">
          <Card>
            <CardHeader><CardTitle>Details</CardTitle></CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <FormField id="name" label="Product name" className="sm:col-span-2" error={e.name}
                {...register("name", { required: "Name is required", minLength: { value: 2, message: "Too short" } })} />
              <FormField id="product_code" label="Product code (optional)" error={e.product_code} {...register("product_code")} />
              <FormField id="brand_id" label="Brand" error={e.brand_id}>
                <NativeSelect id="brand_id" {...register("brand_id")}>
                  <option value="">No brand</option>
                  {brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="category_id" label="Category" error={e.category_id}>
                <NativeSelect id="category_id" aria-invalid={!!e.category_id} {...register("category_id", { required: "Choose a category" })} onChange={onCategoryChange}>
                  <option value="">Select category</option>
                  {tree.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="subcategory_id" label="Subcategory" error={e.subcategory_id}>
                <NativeSelect id="subcategory_id" disabled={!subcategories.length} {...register("subcategory_id")}>
                  <option value="">{subcategories.length ? "None" : "No subcategories"}</option>
                  {subcategories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="description" label="Description" className="sm:col-span-2" error={e.description}>
                <Textarea id="description" rows={5} {...register("description")} />
              </FormField>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Tax</CardTitle>
              <CardDescription>GST rates offered here come from Settings → Tax.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <FormField id="gst_rate" label="GST rate" error={e.gst_rate}>
                <NativeSelect id="gst_rate" aria-invalid={!!e.gst_rate} {...register("gst_rate", { required: "Choose a GST rate" })}>
                  <option value="">Select</option>
                  {options.gst_rates.map((r) => <option key={r} value={r}>{r}%</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="hsn_code" label="HSN code" inputMode="numeric" maxLength={8} error={e.hsn_code}
                {...register("hsn_code", { required: "HSN code is required", pattern: { value: /^(\d{4}|\d{6}|\d{8})$/, message: "4, 6 or 8 digits" } })} />
              <div className="flex items-center justify-between gap-3 self-end rounded-md border px-3 py-2">
                <Label htmlFor="price_includes_gst">Prices include GST</Label>
                <Controller control={control} name="price_includes_gst"
                  render={({ field }) => <Switch id="price_includes_gst" checked={field.value} onCheckedChange={field.onChange} />} />
              </div>
            </CardContent>
          </Card>

          {(isNew || !product.has_variants) && (
            <Card>
              <CardHeader className="flex flex-row items-start justify-between gap-4">
                <div className="grid gap-1.5">
                  <CardTitle>{hasVariants ? "Variants" : "Pricing & stock"}</CardTitle>
                  <CardDescription>
                    {hasVariants ? "Each variant has its own SKU, prices and stock." : "Discounts for members and vouchers are always taken from the sale value, never from MRP."}
                  </CardDescription>
                </div>
                {isNew && (
                  <div className="flex shrink-0 items-center gap-2">
                    <Label htmlFor="has_variants" className="text-sm">Has variants</Label>
                    <Switch id="has_variants" checked={hasVariants} onCheckedChange={toggleVariants} />
                  </div>
                )}
              </CardHeader>
              <CardContent className="grid gap-6">
                {(hasVariants ? fields : fields.slice(0, 1)).map((f, i) => (
                  <div key={f.id} className={hasVariants ? "rounded-lg border p-4" : undefined}>
                    {hasVariants && (
                      <div className="mb-3 flex items-center justify-between">
                        <p className="text-sm font-medium">Variant {i + 1}</p>
                        {fields.length > 1 && (
                          <Button type="button" size="sm" variant="ghost" className="text-destructive" onClick={() => remove(i)}>
                            <Trash2 /> Remove
                          </Button>
                        )}
                      </div>
                    )}
                    <VariantPricingFields index={i} register={register} control={control} errors={errors} canViewCost={canViewCost}
                      isNew={isNew} gstRate={gstRate} includesGst={includesGst} showAttrs={hasVariants} unit={unit} />
                  </div>
                ))}
                {hasVariants && (
                  <Button type="button" variant="outline" className="w-fit" onClick={() => append(emptyVariant([{ key: "", value: "" }]))}>
                    <Plus /> Add another variant
                  </Button>
                )}
                {errors.variants?.message && <p role="alert" className="text-sm text-destructive">{errors.variants.message}</p>}
              </CardContent>
            </Card>
          )}

          {!isNew && product.has_variants && <VariantsCard product={product} onChanged={onChanged} />}
          {!isNew && <ImagesCard product={product} maxImages={options.max_images_per_product} onChanged={onChanged} />}
          {!isNew && <MemberPricesCard productId={product.id} version={revision} canManagePlans={hasPermission("memberships.manage")} />}
          {!isNew && <PriceHistoryCard productId={product.id} canViewCost={product.can_view_cost} version={revision} />}
        </div>

        <div className="grid gap-6 lg:sticky lg:top-24">
          <Card>
            <CardHeader><CardTitle>Visibility</CardTitle></CardHeader>
            <CardContent className="grid gap-4">
              <FormField id="status" label="Status" error={e.status} hint="Only active products appear in the store.">
                <NativeSelect id="status" {...register("status")}>
                  <option value="draft">Draft</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </NativeSelect>
              </FormField>
              <div className="flex items-center justify-between">
                <Label htmlFor="is_featured">Featured on home page</Label>
                <Controller control={control} name="is_featured" render={({ field }) => <Switch id="is_featured" checked={field.value} onCheckedChange={field.onChange} />} />
              </div>
              <div className="flex items-center justify-between">
                <Label htmlFor="is_returnable">Customers can return it</Label>
                <Controller control={control} name="is_returnable" render={({ field }) => <Switch id="is_returnable" checked={field.value} onCheckedChange={field.onChange} />} />
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Inventory & shipping</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-2 gap-4">
              <FormField id="unit" label="Unit" error={e.unit}>
                <NativeSelect id="unit" {...register("unit")}>
                  {options.units.map((u) => <option key={u} value={u}>{u}</option>)}
                </NativeSelect>
              </FormField>
              <FormField id="min_stock" label="Low-stock alert at" inputMode="decimal" error={e.min_stock} {...register("min_stock", QTY)} />
              <FormField id="weight_grams" label="Weight (g)" inputMode="decimal" className="col-span-2" error={e.weight_grams} {...register("weight_grams")} />
              <FormField id="length_mm" label="Length (mm)" inputMode="decimal" error={e.length_mm} {...register("length_mm")} />
              <FormField id="width_mm" label="Width (mm)" inputMode="decimal" error={e.width_mm} {...register("width_mm")} />
              <FormField id="height_mm" label="Height (mm)" inputMode="decimal" error={e.height_mm} {...register("height_mm")} />
            </CardContent>
          </Card>
          {isNew && (
            <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">You can upload product images after the product is created.</p>
          )}
        </div>
      </div>
    </form>
  );
}

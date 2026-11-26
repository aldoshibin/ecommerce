"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ImageOff, Plus, Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatMoney, formatQty, mediaUrl } from "@/lib/format";
import { brandService, categoryService, productService } from "@/services/catalog.service";
import { STATUS_TONE, STOCK_LABEL, STOCK_TONE } from "@/components/admin/products/constants";


function ProductsPage() {
  const router = useRouter();
  const list = useListQuery(productService.list, {
    filters: { category_id: "", brand_id: "", status: "", stock: "" },
    sort: "-updated",
  });
  const { data: tree } = useApiQuery(categoryService.tree);
  const { data: brands } = useApiQuery(brandService.all);

  const categoryOptions = [{ value: "", label: "All categories" }];
  for (const c of tree ?? []) {
    categoryOptions.push({ value: String(c.id), label: c.name });
    for (const k of c.children) categoryOptions.push({ value: String(k.id), label: `  ↳ ${k.name}` });
  }

  const columns = [
    {
      key: "name", header: "Product", sort: "name",
      cell: (p) => (
        <div className="flex items-center gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center overflow-hidden rounded-md border bg-muted">
            {p.thumb_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={mediaUrl(p.thumb_url)} alt="" className="size-full object-cover" />
            ) : <ImageOff className="size-4 text-muted-foreground" />}
          </div>
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 font-medium">
              <span className="truncate">{p.name}</span>
              {p.is_featured && <Star className="size-3.5 shrink-0 fill-warning text-warning" aria-label="Featured" />}
            </p>
            <p className="font-mono text-xs text-muted-foreground">
              {p.sku}{p.has_variants && ` · ${p.variant_count} variants`}
            </p>
          </div>
        </div>
      ),
    },
    { key: "category", header: "Category", cell: (p) => <span className="text-muted-foreground">{p.subcategory ? `${p.category} › ${p.subcategory}` : p.category}</span> },
    {
      key: "price", header: "Price", sort: "price",
      cell: (p) => (
        <div className="tabular whitespace-nowrap">
          <p className="font-medium">
            {formatMoney(p.min_sale_value)}{p.max_sale_value !== p.min_sale_value && <span className="text-muted-foreground"> +</span>}
          </p>
          {p.min_mrp && p.min_mrp !== p.min_sale_value && <p className="text-xs text-muted-foreground line-through">{formatMoney(p.min_mrp)}</p>}
        </div>
      ),
    },
    {
      key: "stock", header: "Stock", sort: "stock",
      cell: (p) => (
        <div className="whitespace-nowrap">
          <StatusBadge tone={STOCK_TONE[p.stock_status]}>{STOCK_LABEL[p.stock_status]}</StatusBadge>
          <p className="tabular mt-0.5 text-xs text-muted-foreground">{formatQty(p.stock_available)} {p.unit}</p>
        </div>
      ),
    },
    { key: "status", header: "Status", cell: (p) => <StatusBadge tone={STATUS_TONE[p.status]} dot={false}><span className="capitalize">{p.status}</span></StatusBadge> },
  ];

  return (
    <>
      <PageHeader title="Products" description="Your catalogue. Prices shown are what customers pay before member and voucher discounts."
        actions={<Button asChild><Link href="/admin/products/new"><Plus /> Add product</Link></Button>} />
      <DataTable label="Products" columns={columns} list={list} searchPlaceholder="Search name, SKU, barcode or HSN"
        onRowClick={(p) => router.push(`/admin/products/${p.id}`)} emptyTitle="No products yet"
        emptyDescription="Add your first product. You can upload images once it's saved."
        emptyAction={<Button asChild><Link href="/admin/products/new"><Plus /> Add product</Link></Button>}
        filters={
          <>
            <FilterSelect label="Category" value={list.filters.category_id} onChange={(v) => list.setFilter("category_id", v)} options={categoryOptions} />
            <FilterSelect label="Brand" value={list.filters.brand_id} onChange={(v) => list.setFilter("brand_id", v)}
              options={[{ value: "", label: "All brands" }, ...(brands ?? []).map((b) => ({ value: String(b.id), label: b.name }))]} />
            <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
              options={[{ value: "", label: "Any status" }, { value: "active", label: "Active" }, { value: "draft", label: "Draft" }, { value: "inactive", label: "Inactive" }]} />
            <FilterSelect label="Stock" value={list.filters.stock} onChange={(v) => list.setFilter("stock", v)}
              options={[{ value: "", label: "Any stock" }, { value: "in", label: "In stock" }, { value: "low", label: "Low stock" }, { value: "out", label: "Out of stock" }]} />
          </>
        } />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="products.manage">
      <ProductsPage />
    </RequirePermission>
  );
}

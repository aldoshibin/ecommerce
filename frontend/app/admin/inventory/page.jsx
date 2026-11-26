"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, Boxes, History, PackageX, SlidersHorizontal, Wallet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { AdjustDialog } from "@/components/admin/purchasing/AdjustDialog";
import { STOCK_LABEL, STOCK_TONE } from "@/components/admin/products/constants";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatMoney, formatQty } from "@/lib/format";
import { cn } from "@/lib/utils";
import { categoryService } from "@/services/catalog.service";
import { inventoryService } from "@/services/purchasing.service";
import { EmptyState } from "@/components/shared/EmptyState";

function SummaryCard({ icon: Icon, label, value, tone, onClick, active }) {
  const Comp = onClick ? "button" : "div";
  return (
    <Comp type={onClick ? "button" : undefined} onClick={onClick}
      className={cn("flex items-center gap-4 rounded-xl border bg-card p-4 text-left shadow-xs", onClick && "hover:border-primary/40", active && "ring-2 ring-primary")}>
      <span className={cn("flex size-10 items-center justify-center rounded-lg", tone)}><Icon className="size-5" /></span>
      <span><span className="block text-xs text-muted-foreground">{label}</span><span className="tabular text-xl font-semibold">{value}</span></span>
    </Comp>
  );
}

export default function InventoryPage() {
  const { hasPermission } = useAuth();
  const canAdjust = hasPermission("inventory.manage");
  const canRead = canAdjust || hasPermission("purchases.manage") || hasPermission("products.manage");
  const list = useListQuery(inventoryService.list, { filters: { stock: "", category_id: "" }, sort: "name" });
  const { data: summary, reload: reloadSummary } = useApiQuery(inventoryService.summary, { enabled: canRead });
  const { data: tree } = useApiQuery(categoryService.tree, { enabled: canRead });
  const [adjusting, setAdjusting] = useState(null);

  if (!canRead) return <EmptyState title="You don't have access to this page" />;
  const showValue = summary && summary.stock_value !== undefined;

  const columns = [
    { key: "product", header: "Product", sort: "name",
      cell: (r) => (<div><p className="font-medium">{r.product_name}{r.variant_name && ` – ${r.variant_name}`}</p><p className="font-mono text-xs text-muted-foreground">{r.sku}</p></div>) },
    { key: "available", header: "Available", sort: "stock",
      cell: (r) => <span className="tabular font-medium">{formatQty(r.available)} <span className="text-xs font-normal text-muted-foreground">{r.unit}</span></span> },
    { key: "reserved", header: "Reserved", cell: (r) => <span className="tabular text-muted-foreground">{formatQty(r.reserved)}</span> },
    { key: "min_stock", header: "Alert at", cell: (r) => <span className="tabular text-muted-foreground">{formatQty(r.min_stock)}</span> },
    { key: "status", header: "Status", cell: (r) => <StatusBadge tone={STOCK_TONE[r.status]}>{STOCK_LABEL[r.status]}</StatusBadge> },
    ...(showValue ? [{ key: "value", header: "Value", sort: "value",
      cell: (r) => Number(r.quantity) === 0 ? <span className="text-muted-foreground">—</span>
        : <div className="tabular"><p>{formatMoney(r.stock_value)}</p><p className="text-xs text-muted-foreground">@ {formatMoney(r.avg_cost)} avg</p></div> }] : []),
    { key: "actions", header: <span className="sr-only">Actions</span>, className: "text-right",
      cell: (r) => (
        <div className="flex justify-end gap-1" onClick={(e) => e.stopPropagation()}>
          <Button asChild size="icon" variant="ghost" aria-label={`Stock history for ${r.sku}`}><Link href={`/admin/inventory/ledger?variant=${r.variant_id}`}><History /></Link></Button>
          {canAdjust && <Button size="sm" variant="outline" onClick={() => setAdjusting(r)} aria-label={`Adjust stock for ${r.sku}`}><SlidersHorizontal /> Adjust</Button>}
        </div>
      ) },
  ];

  const catOptions = [{ value: "", label: "All categories" }];
  for (const c of tree ?? []) { catOptions.push({ value: String(c.id), label: c.name }); for (const k of c.children) catOptions.push({ value: String(k.id), label: `  ↳ ${k.name}` }); }

  return (
    <>
      <PageHeader title="Inventory" description="Live stock for every product variant. Every change is recorded in the stock ledger."
        actions={<Button asChild variant="outline"><Link href="/admin/inventory/ledger"><History /> Stock ledger</Link></Button>} />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4" data-testid="inventory-summary">
        {!summary ? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />) : (
          <>
            <SummaryCard icon={Boxes} label="Products tracked" value={summary.sku_count} tone="bg-secondary text-primary"
              onClick={() => list.setFilter("stock", "")} active={list.filters.stock === ""} />
            <SummaryCard icon={AlertTriangle} label="Low stock" value={summary.low_stock} tone="bg-warning/15 text-[oklch(0.45_0.11_70)]"
              onClick={() => list.setFilter("stock", "low")} active={list.filters.stock === "low"} />
            <SummaryCard icon={PackageX} label="Out of stock" value={summary.out_of_stock} tone="bg-destructive/10 text-destructive"
              onClick={() => list.setFilter("stock", "out")} active={list.filters.stock === "out"} />
            {showValue
              ? <SummaryCard icon={Wallet} label="Stock value (avg cost)" value={formatMoney(summary.stock_value)} tone="bg-accent text-accent-foreground" />
              : <SummaryCard icon={Boxes} label="Units on hand" value={formatQty(summary.units_on_hand)} tone="bg-accent text-accent-foreground" />}
          </>
        )}
      </div>
      <DataTable label="Stock levels" columns={columns} list={list} rowKey={(r) => r.variant_id} searchPlaceholder="Search product, SKU or barcode"
        emptyTitle="No products yet"
        filters={
          <>
            <FilterSelect label="Stock status" value={list.filters.stock} onChange={(v) => list.setFilter("stock", v)}
              options={[{ value: "", label: "Any stock" }, { value: "alerts", label: "Needs attention (low + out)" }, { value: "low", label: "Low stock" },
                { value: "out", label: "Out of stock" }, { value: "in", label: "In stock" }]} />
            <FilterSelect label="Category" value={list.filters.category_id} onChange={(v) => list.setFilter("category_id", v)} options={catOptions} />
          </>
        } />
      {adjusting && <AdjustDialog row={adjusting} onClose={() => setAdjusting(null)} onSaved={() => { list.reload(); reloadSummary(); }} />}
    </>
  );
}

"use client";

import { Suspense, useMemo } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterDate, FilterSelect } from "@/components/shared/DataTable";
import { PageLoader } from "@/components/shared/PageLoader";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime, formatMoney, formatQty } from "@/lib/format";
import { cn } from "@/lib/utils";
import { inventoryService } from "@/services/purchasing.service";

const TYPES = [
  ["", "All movements"], ["opening", "Opening stock"], ["purchase_receipt", "Purchase receipts"], ["purchase_return", "Returns to supplier"],
  ["adjustment", "Adjustments"], ["sale", "Sales"], ["sale_return", "Customer returns"],
];

function Ledger() {
  const variant = useSearchParams().get("variant");
  const fetchPage = useMemo(() => (params) => inventoryService.ledger({ ...params, ...(variant ? { variant_id: variant } : {}) }), [variant]);
  const list = useListQuery(fetchPage, { filters: { type: "", date_from: "", date_to: "" } });
  const showCost = list.data?.items?.[0] && "unit_cost" in list.data.items[0];

  const columns = [
    { key: "when", header: "When", cell: (t) => <span className="whitespace-nowrap">{formatDateTime(t.created_at)}</span> },
    { key: "product", header: "Product", cell: (t) => <div><p className="font-medium">{t.product_name}{t.variant_name && ` – ${t.variant_name}`}</p><p className="font-mono text-xs text-muted-foreground">{t.sku}</p></div> },
    { key: "type", header: "Movement", cell: (t) => <div><p>{t.type_label}</p>{t.reason && <p className="text-xs text-muted-foreground capitalize">{t.reason.replace("_", " ")}</p>}</div> },
    { key: "qty", header: "Change", cell: (t) => {
      const n = Number(t.quantity);
      return <span className={cn("tabular font-medium", n > 0 ? "text-[oklch(0.42_0.12_155)]" : "text-destructive")}>{n > 0 ? "+" : ""}{formatQty(t.quantity)}</span>;
    } },
    { key: "balance", header: "Balance", cell: (t) => <span className="tabular">{formatQty(t.balance_after)} {t.unit}</span> },
    ...(showCost ? [{ key: "cost", header: "Unit cost", cell: (t) => <span className="tabular text-muted-foreground">{formatMoney(t.unit_cost)}</span> }] : []),
    { key: "note", header: "Reference / note", cell: (t) => <div className="max-w-64 text-xs text-muted-foreground"><p className="truncate">{t.note || "—"}</p>{t.by && <p>by {t.by}</p>}</div> },
  ];

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="mb-2 -ml-2"><Link href="/admin/inventory"><ArrowLeft /> Inventory</Link></Button>
      <PageHeader title="Stock ledger" description={variant ? "Movements for one product variant." : "Every stock movement, newest first. Entries can't be edited or deleted."} />
      <DataTable label="Stock ledger" columns={columns} list={list} searchPlaceholder="Search product, SKU or note" emptyTitle="No stock movements yet"
        filters={
          <>
            <FilterSelect label="Movement type" value={list.filters.type} onChange={(v) => list.setFilter("type", v)} options={TYPES.map(([value, label]) => ({ value, label }))} />
            <FilterDate label="From" value={list.filters.date_from} onChange={(v) => list.setFilter("date_from", v)} />
            <FilterDate label="to" value={list.filters.date_to} onChange={(v) => list.setFilter("date_to", v)} />
          </>
        } />
    </>
  );
}

export default function Page() {
  return <Suspense fallback={<PageLoader />}><Ledger /></Suspense>;
}

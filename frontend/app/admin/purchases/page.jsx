"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterDate, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { PAYMENT_STATUS, PO_STATUS, purchaseService, supplierService } from "@/services/purchasing.service";

function PurchasesPage() {
  const router = useRouter();
  const list = useListQuery(purchaseService.list, { filters: { status: "", supplier_id: "", date_from: "", date_to: "" }, sort: "-date" });
  const { data: suppliers } = useApiQuery(supplierService.active);

  const columns = [
    { key: "po_number", header: "Order", cell: (po) => <span className="font-mono text-xs font-medium">{po.po_number}</span> },
    { key: "supplier", header: "Supplier", cell: (po) => po.supplier.name },
    { key: "order_date", header: "Date", sort: "date", cell: (po) => formatDate(po.order_date) },
    { key: "status", header: "Status", cell: (po) => <StatusBadge tone={PO_STATUS[po.status].tone}>{PO_STATUS[po.status].label}</StatusBadge> },
    { key: "total", header: "Order value", sort: "total", cell: (po) => <span className="tabular">{formatMoney(po.total)}</span> },
    {
      key: "payment", header: "Payment",
      cell: (po) => (
        <div>
          <StatusBadge tone={PAYMENT_STATUS[po.payment_status].tone} dot={false}>{PAYMENT_STATUS[po.payment_status].label}</StatusBadge>
          {Number(po.outstanding) > 0 && <p className="tabular mt-0.5 text-xs text-muted-foreground">{formatMoney(po.outstanding)} due</p>}
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Purchase orders" description="Order from suppliers, receive goods into stock, and track what you owe."
        actions={<Button asChild><Link href="/admin/purchases/new"><Plus /> New purchase order</Link></Button>} />
      <DataTable label="Purchase orders" columns={columns} list={list} searchPlaceholder="Search order number or supplier"
        onRowClick={(po) => router.push(`/admin/purchases/${po.id}`)} emptyTitle="No purchase orders yet"
        filters={
          <>
            <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
              options={[{ value: "", label: "Any status" }, { value: "open", label: "Open (awaiting goods)" },
                ...Object.entries(PO_STATUS).map(([value, s]) => ({ value, label: s.label }))]} />
            <FilterSelect label="Supplier" value={list.filters.supplier_id} onChange={(v) => list.setFilter("supplier_id", v)}
              options={[{ value: "", label: "All suppliers" }, ...(suppliers ?? []).map((s) => ({ value: String(s.id), label: s.name }))]} />
            <FilterDate label="From" value={list.filters.date_from} onChange={(v) => list.setFilter("date_from", v)} />
            <FilterDate label="to" value={list.filters.date_to} onChange={(v) => list.setFilter("date_to", v)} />
          </>
        } />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="purchases.manage"><PurchasesPage /></RequirePermission>;
}

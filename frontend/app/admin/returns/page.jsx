"use client";

import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ReturnStatusBadge } from "@/components/orders/FulfilmentBits";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { RETURN_STATUS, fulfilmentAdminService } from "@/services/fulfilment.service";

const STATUS_OPTIONS = [{ value: "open", label: "Open (to handle)" }, { value: "", label: "All" },
  ...Object.entries(RETURN_STATUS).map(([value, s]) => ({ value, label: s.label }))];

function ReturnsPage() {
  const router = useRouter();
  const list = useListQuery(fulfilmentAdminService.returns, { filters: { status: "open" } });
  const columns = [
    { key: "number", header: "Return", cell: (r) => <div><p className="font-mono text-sm font-medium">{r.number}</p><p className="text-xs text-muted-foreground">{formatDateTime(r.requested_at)}</p></div> },
    { key: "order", header: "Order", cell: (r) => <div className="text-sm"><p className="font-mono">{r.order.order_number}</p><p className="text-xs text-muted-foreground">{r.order.customer}</p></div> },
    { key: "items", header: "Items", cell: (r) => <span className="text-sm">{r.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</span> },
    { key: "reason", header: "Reason", cell: (r) => <span className="text-sm">{r.reason_label}</span> },
    { key: "refund", header: "Refund", cell: (r) => <span className="font-medium tabular">{formatMoney(r.refund_amount)}</span> },
    { key: "status", header: "Status", cell: (r) => <ReturnStatusBadge status={r.status} /> },
  ];
  return (
    <>
      <PageHeader title="Returns" description="Approve, receive and refund returns. Refunds are worked out from the order, and each one issues a GST credit note." />
      <DataTable label="Returns" columns={columns} list={list} searchPlaceholder="Return no., order no., customer"
        onRowClick={(r) => router.push(`/admin/returns/${r.id}`)} emptyTitle="No returns here" emptyDescription="Customers request returns from delivered orders."
        filters={<FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />} />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="returns.manage"><ReturnsPage /></RequirePermission>;
}

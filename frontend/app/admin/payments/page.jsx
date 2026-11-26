"use client";

import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { PAY_METHOD, orderAdminService } from "@/services/order.service";

const STATUS = { created: { label: "Started", tone: "muted" }, captured: { label: "Received", tone: "success" }, failed: { label: "Failed", tone: "danger" } };
const STATUS_OPTIONS = [{ value: "", label: "Any status" }, ...Object.entries(STATUS).map(([value, s]) => ({ value, label: s.label }))];
const GATEWAY_OPTIONS = [{ value: "", label: "Any channel" }, { value: "razorpay", label: "Razorpay" }, { value: "fake", label: "Test gateway" }, { value: "cod", label: "Cash on delivery" }];

function PaymentsPage() {
  const router = useRouter();
  const list = useListQuery(orderAdminService.payments, { filters: { status: "", gateway: "" } });
  const columns = [
    { key: "at", header: "When", cell: (p) => <span className="text-sm whitespace-nowrap">{formatDateTime(p.at)}</span> },
    { key: "for", header: "For", cell: (p) => <div><p className="font-mono text-sm">{p.for}</p><p className="text-xs text-muted-foreground">{p.kind === "order" ? "Order" : "Membership"}</p></div> },
    { key: "customer", header: "Customer", cell: (p) => <div className="text-sm"><p>{p.customer.name}</p><p className="text-xs text-muted-foreground">{p.customer.email}</p></div> },
    { key: "method", header: "Method", cell: (p) => (
      <div className="text-sm">
        <p>{p.gateway === "cod" ? "Cash" : PAY_METHOD[p.method] ?? "—"}</p>
        <p className="font-mono text-[11px] text-muted-foreground">{p.gateway_payment_id ?? p.gateway}</p>
      </div>
    ) },
    { key: "status", header: "Status", cell: (p) => (
      <div className="grid justify-items-start gap-0.5">
        <StatusBadge tone={STATUS[p.status].tone}>{STATUS[p.status].label}</StatusBadge>
        {p.verified_via && <span className="text-[11px] text-muted-foreground">via {p.verified_via}</span>}
        {p.failure_reason && <span className="max-w-60 text-xs text-destructive">{p.failure_reason}</span>}
      </div>
    ) },
    { key: "amount", header: "Amount", cell: (p) => <span className="font-medium tabular">{formatMoney(p.amount)}</span> },
  ];
  return (
    <>
      <PageHeader title="Payments" description="Every payment attempt: online (verified with the gateway), cash collected on delivery and memberships." />
      <DataTable label="Payments" columns={columns} list={list} searchPlaceholder="Order / membership no., payment id, customer"
        onRowClick={(p) => p.order_id && router.push(`/admin/orders/${p.order_id}`)} emptyTitle="No payments yet"
        filters={(
          <>
            <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />
            <FilterSelect label="Channel" value={list.filters.gateway} onChange={(v) => list.setFilter("gateway", v)} options={GATEWAY_OPTIONS} />
          </>
        )} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="payments.manage">
      <PaymentsPage />
    </RequirePermission>
  );
}

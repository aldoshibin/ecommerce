"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle } from "lucide-react";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/DashboardShell";
import { OrderStatusBadge, PaymentStatusBadge } from "@/components/orders/OrderBits";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { ORDER_STATUS, PAYMENT_STATUS, orderAdminService } from "@/services/order.service";

const STATUS_OPTIONS = [{ value: "", label: "Any status" }, ...Object.entries(ORDER_STATUS).map(([value, s]) => ({ value, label: s.label }))];
const PAY_OPTIONS = [{ value: "", label: "Any payment" }, ...Object.entries(PAYMENT_STATUS).map(([value, s]) => ({ value, label: s.label }))];
const METHOD_OPTIONS = [{ value: "", label: "Online & COD" }, { value: "online", label: "Online" }, { value: "cod", label: "Cash on delivery" }];

function OrdersPage() {
  const router = useRouter();
  const sp = useSearchParams();
  const list = useListQuery(orderAdminService.list, {
    filters: { status: sp.get("status") ?? "", payment_status: "", payment_method: "", date_from: "", date_to: "",
      attention: sp.get("attention") === "true" ? "true" : "", customer_id: sp.get("customer") ?? "" },
  });
  const f = list.filters;
  const columns = [
    { key: "number", header: "Order", cell: (o) => (
      <div>
        <p className="flex items-center gap-1.5 font-mono text-sm font-medium">{o.order_number}{o.needs_attention && <AlertTriangle className="size-4 text-destructive" aria-label="Needs attention" />}</p>
        <p className="text-xs text-muted-foreground">{formatDateTime(o.placed_at)}</p>
      </div>
    ) },
    { key: "customer", header: "Customer", cell: (o) => <div className="text-sm"><p>{o.customer.name}</p><p className="text-xs text-muted-foreground">{o.customer.phone || o.customer.email}</p></div> },
    { key: "items", header: "Items", cell: (o) => <span className="tabular">{o.items_count}</span> },
    { key: "total", header: "Total", cell: (o) => <span className="font-medium tabular">{formatMoney(o.grand_total)}</span> },
    { key: "payment", header: "Payment", cell: (o) => <div className="grid justify-items-start gap-1"><PaymentStatusBadge status={o.payment_status} /><span className="text-xs text-muted-foreground">{o.payment_method === "cod" ? "COD" : "Online"} · {o.shipping_method === "pickup" ? "Pickup" : "Delivery"}</span></div> },
    { key: "status", header: "Status", cell: (o) => <OrderStatusBadge status={o.status} /> },
  ];
  return (
    <>
      <PageHeader title="Orders" description="Search, filter and fulfil orders. Payments are confirmed by the gateway, never by the browser." />
      <DataTable label="Orders" columns={columns} list={list} searchPlaceholder="Order no., name, email or phone"
        onRowClick={(o) => router.push(`/admin/orders/${o.id}`)} emptyTitle="No orders found" emptyDescription="Orders placed in the store appear here."
        filters={(
          <>
            <FilterSelect label="Order status" value={f.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />
            <FilterSelect label="Payment status" value={f.payment_status} onChange={(v) => list.setFilter("payment_status", v)} options={PAY_OPTIONS} />
            <FilterSelect label="Payment method" value={f.payment_method} onChange={(v) => list.setFilter("payment_method", v)} options={METHOD_OPTIONS} />
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">From
              <Input type="date" value={f.date_from} onChange={(e) => list.setFilter("date_from", e.target.value)} className="h-9 w-36" aria-label="Placed from" />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">To
              <Input type="date" value={f.date_to} onChange={(e) => list.setFilter("date_to", e.target.value)} className="h-9 w-36" aria-label="Placed to" />
            </label>
            <label className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={f.attention === "true"} onChange={(e) => list.setFilter("attention", e.target.checked ? "true" : "")} className="accent-[var(--primary)]" />
              Needs attention
            </label>
          </>
        )} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="orders.manage">
      <OrdersPage />
    </RequirePermission>
  );
}

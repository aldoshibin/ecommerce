"use client";

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { Gift } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { GrantDialog, MemberDialog, MemberStatus } from "@/components/admin/memberships/MemberDialogs";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { KIND_LABEL, memberAdminService, planAdminService } from "@/services/membership.service";

const STATUS_OPTIONS = [
  { value: "", label: "Any status" },
  { value: "pending", label: "Awaiting payment" },
  { value: "current", label: "Active now" },
  { value: "scheduled", label: "Starts later" },
  { value: "expired", label: "Expired" },
  { value: "cancelled", label: "Cancelled" },
  { value: "upgraded", label: "Upgraded" },
];

function MembersPage() {
  const params = useSearchParams();
  const list = useListQuery(memberAdminService.list, { filters: { status: params.get("status") ?? "", plan_id: params.get("plan_id") ?? "" } });
  const { data: plans } = useApiQuery(planAdminService.list);
  const [openId, setOpenId] = useState(null);
  const [granting, setGranting] = useState(false);

  const columns = [
    { key: "number", header: "Number", cell: (m) => <span className="font-mono text-xs">{m.number}</span> },
    {
      key: "customer", header: "Customer",
      cell: (m) => <div><p className="font-medium">{m.customer.name}</p><p className="text-xs text-muted-foreground">{m.customer.phone || m.customer.email}</p></div>,
    },
    { key: "plan", header: "Plan", cell: (m) => <span>{m.plan.name} <span className="text-xs text-muted-foreground">· {KIND_LABEL[m.kind]}</span></span> },
    { key: "period", header: "Period", cell: (m) => <span className="text-sm whitespace-nowrap">{m.starts_at ? `${formatDate(m.starts_at)} – ${formatDate(m.ends_at)}` : "—"}</span> },
    {
      key: "amount", header: "Amount",
      cell: (m) => m.status === "pending"
        ? <span className="tabular font-medium">{formatMoney(m.amount_due)} due</span>
        : <span className="tabular">{formatMoney(m.amount_paid)}{Number(m.refund_amount) > 0 && <span className="block text-xs text-muted-foreground">{formatMoney(m.refund_amount)} refunded</span>}</span>,
    },
    { key: "status", header: "Status", cell: (m) => <MemberStatus m={m} /> },
  ];

  return (
    <>
      <PageHeader title="Members" description="Membership requests and members. Activate a request once its fee is paid at the counter."
        actions={<Button variant="outline" disabled={!plans?.length} onClick={() => setGranting(true)}><Gift /> Grant complimentary</Button>} />
      <DataTable label="Memberships" columns={columns} list={list} searchPlaceholder="Search name, email, phone or number"
        onRowClick={(m) => setOpenId(m.id)} emptyTitle="No memberships yet"
        filters={<>
          <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />
          <FilterSelect label="Plan" value={list.filters.plan_id} onChange={(v) => list.setFilter("plan_id", v)}
            options={[{ value: "", label: "Any plan" }, ...(plans ?? []).map((p) => ({ value: String(p.id), label: p.name }))]} />
        </>} />
      {openId && <MemberDialog id={openId} onClose={() => setOpenId(null)} onChanged={list.reload} />}
      {granting && <GrantDialog plans={plans.filter((p) => p.status === "active")} onClose={() => setGranting(false)} onSaved={list.reload} />}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="memberships.manage">
      <MembersPage />
    </RequirePermission>
  );
}

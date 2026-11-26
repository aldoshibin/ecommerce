"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { formatMoney } from "@/lib/format";
import { INDIAN_STATES } from "@/lib/indian-states";
import { supplierService } from "@/services/purchasing.service";
import { SupplierDialog } from "./SupplierDialog";

const stateName = (code) => INDIAN_STATES.find((s) => s.code === code)?.name ?? code;

function SuppliersPage() {
  const router = useRouter();
  const list = useListQuery(supplierService.list, { filters: { status: "" }, sort: "name" });
  const [adding, setAdding] = useState(false);

  const columns = [
    {
      key: "name", header: "Supplier", sort: "name",
      cell: (s) => (
        <div>
          <p className="font-medium">{s.name}</p>
          <p className="font-mono text-xs text-muted-foreground">{s.code}{s.gstin && ` · ${s.gstin}`}</p>
        </div>
      ),
    },
    { key: "contact", header: "Contact", cell: (s) => <span className="text-muted-foreground">{[s.contact_person, s.phone].filter(Boolean).join(" · ") || "—"}</span> },
    { key: "state", header: "State", cell: (s) => stateName(s.state_code) },
    {
      key: "outstanding", header: "You owe",
      cell: (s) => {
        const v = Number(s.balance?.outstanding ?? 0);
        return <span className={v < 0 ? "tabular text-[oklch(0.42_0.12_155)]" : "tabular font-medium"}>{v < 0 ? `${formatMoney(-v)} advance` : formatMoney(v)}</span>;
      },
    },
    { key: "is_active", header: "Status", cell: (s) => <ActiveBadge active={s.is_active} /> },
  ];

  return (
    <>
      <PageHeader title="Suppliers" description="Who you buy from, and what you owe them."
        actions={<Button onClick={() => setAdding(true)}><Plus /> Add supplier</Button>} />
      <DataTable label="Suppliers" columns={columns} list={list} searchPlaceholder="Search name, code, GSTIN or phone"
        onRowClick={(s) => router.push(`/admin/suppliers/${s.id}`)} emptyTitle="No suppliers yet"
        emptyAction={<Button onClick={() => setAdding(true)}><Plus /> Add supplier</Button>}
        filters={<FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
          options={[{ value: "", label: "Any status" }, { value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }]} />} />
      {adding && <SupplierDialog onClose={() => setAdding(false)} onSaved={(s) => router.push(`/admin/suppliers/${s.id}`)} />}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="purchases.manage">
      <SuppliersPage />
    </RequirePermission>
  );
}

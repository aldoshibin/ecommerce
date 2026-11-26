"use client";

import { useRouter } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterDate, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatRelative } from "@/lib/format";
import { customerAdminService } from "@/services/admin.service";

function CustomersPage() {
  const router = useRouter();
  const list = useListQuery(customerAdminService.list, {
    filters: { status: "", joined_from: "", joined_to: "" },
    sort: "-created",
  });

  const columns = [
    {
      key: "full_name",
      header: "Customer",
      sort: "name",
      cell: (c) => (
        <div>
          <p className="font-medium">{c.full_name}</p>
          <p className="flex items-center gap-1 text-xs text-muted-foreground">
            {c.email}
            {c.is_email_verified && <CheckCircle2 className="size-3 text-success" aria-label="Verified" />}
          </p>
        </div>
      ),
    },
    { key: "phone", header: "Mobile", cell: (c) => (c.phone ? `+91 ${c.phone}` : <span className="text-muted-foreground">—</span>) },
    { key: "created_at", header: "Joined", sort: "created", cell: (c) => formatDate(c.created_at) },
    { key: "last_login_at", header: "Last sign-in", sort: "last_login", cell: (c) => <span className="text-muted-foreground">{formatRelative(c.last_login_at)}</span> },
    { key: "is_active", header: "Status", cell: (c) => <ActiveBadge active={c.is_active} /> },
  ];

  return (
    <>
      <PageHeader title="Customers" description="Everyone with a customer account. Select a row for details." />
      <DataTable
        label="Customers"
        columns={columns}
        list={list}
        searchPlaceholder="Search name, email or mobile"
        onRowClick={(c) => router.push(`/admin/customers/${c.id}`)}
        emptyTitle="No customers yet"
        emptyDescription="Customers appear here as soon as they register."
        filters={
          <>
            <FilterSelect
              label="Status"
              value={list.filters.status}
              onChange={(v) => list.setFilter("status", v)}
              options={[{ value: "", label: "Any status" }, { value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }]}
            />
            <FilterDate label="Joined from" value={list.filters.joined_from} onChange={(v) => list.setFilter("joined_from", v)} />
            <FilterDate label="to" value={list.filters.joined_to} onChange={(v) => list.setFilter("joined_to", v)} />
          </>
        }
      />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="customers.manage">
      <CustomersPage />
    </RequirePermission>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { COUPON_STATUS, couponAdminService } from "@/services/pricing.service";

const STATUS_OPTIONS = [{ value: "", label: "Any status" }, ...Object.entries(COUPON_STATUS).map(([value, s]) => ({ value, label: s.label }))];

function restrictions(c) {
  const r = [];
  if (c.first_order_only) r.push("First order");
  if (c.plans.length) r.push(c.plans.map((p) => p.name).join(" / "));
  else if (c.members_only) r.push("Members");
  if (c.products.length || c.categories.length) r.push(`${c.products.length + c.categories.length} item rule${c.products.length + c.categories.length > 1 ? "s" : ""}`);
  if (!c.combinable_with_membership) r.push("No stacking");
  return r.join(" · ") || "Everyone, whole cart";
}

function CouponsPage() {
  const router = useRouter();
  const list = useListQuery(couponAdminService.list, { filters: { status: "" } });
  const add = <Button asChild><Link href="/admin/coupons/new"><Plus /> New voucher</Link></Button>;
  const columns = [
    { key: "code", header: "Code", cell: (c) => <div><p className="font-mono font-medium">{c.code}</p><p className="text-xs text-muted-foreground">{c.summary}</p></div> },
    { key: "rules", header: "For", cell: (c) => <span className="text-sm">{restrictions(c)}</span> },
    { key: "dates", header: "Valid", cell: (c) => <span className="text-sm whitespace-nowrap">{c.starts_on || c.expires_on ? `${c.starts_on ? formatDate(c.starts_on) : "Now"} – ${c.expires_on ? formatDate(c.expires_on) : "no end"}` : "Always"}</span> },
    { key: "uses", header: "Used", cell: (c) => <span className="tabular">{c.used_count}{c.usage_limit_total ? ` / ${c.usage_limit_total}` : ""}</span> },
    { key: "given", header: "Discount given", cell: (c) => <span className="tabular">{formatMoney(c.stats.discount_given)}</span> },
    { key: "status", header: "Status", cell: (c) => <StatusBadge tone={COUPON_STATUS[c.status].tone}>{COUPON_STATUS[c.status].label}</StatusBadge> },
  ];
  return (
    <>
      <PageHeader title="Vouchers" description="Codes customers apply at checkout. All rules are checked on the server." actions={add} />
      <DataTable label="Vouchers" columns={columns} list={list} searchPlaceholder="Search code or description"
        onRowClick={(c) => router.push(`/admin/coupons/${c.id}`)} emptyTitle="No vouchers yet"
        filters={<FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="coupons.manage">
      <CouponsPage />
    </RequirePermission>
  );
}

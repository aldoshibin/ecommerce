"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { MethodsTab, PartnersTab, PincodesTab, ReportTab, ShipmentsTab } from "@/components/admin/shipping/ShippingTabs";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useAuth } from "@/context/AuthContext";

const TABS = [
  { key: "shipments", label: "Shipments", Comp: ShipmentsTab },
  { key: "methods", label: "Delivery methods", Comp: MethodsTab, setup: true },
  { key: "pincodes", label: "PIN codes", Comp: PincodesTab, setup: true },
  { key: "partners", label: "Delivery partners", Comp: PartnersTab, setup: true },
  { key: "report", label: "Report", Comp: ReportTab, setup: true },
];

function ShippingPage() {
  const router = useRouter();
  const sp = useSearchParams();
  const { hasPermission } = useAuth();
  const tabs = TABS.filter((t) => !t.setup || hasPermission("shipping.manage"));
  const active = tabs.find((t) => t.key === sp.get("tab")) ?? tabs[0];
  return (
    <>
      <PageHeader title="Shipping" description="Delivery methods and charges, where you deliver, delivery partners, every shipment and how they're doing." />
      <div className="mb-6 flex flex-wrap gap-2" role="tablist" aria-label="Shipping sections">
        {tabs.map((t) => (
          <Button key={t.key} role="tab" aria-selected={active.key === t.key} size="sm" className="rounded-full" variant={active.key === t.key ? "default" : "outline"}
            onClick={() => router.replace(`/admin/shipping?tab=${t.key}`, { scroll: false })}>{t.label}</Button>
        ))}
      </div>
      <active.Comp />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission={["shipping.manage", "orders.manage"]} any><ShippingPage /></RequirePermission>;
}

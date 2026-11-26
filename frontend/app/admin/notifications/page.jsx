"use client";

import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DeliveryLogTab, OffersTab, TemplatesTab } from "@/components/admin/notifications/NotificationTabs";
import { RequirePermission } from "@/components/shared/RequirePermission";

const TABS = [
  { key: "templates", label: "Messages", Comp: TemplatesTab },
  { key: "offers", label: "Promotional offers", Comp: OffersTab },
  { key: "log", label: "Delivery log", Comp: DeliveryLogTab },
];

function NotificationsPage() {
  const router = useRouter();
  const sp = useSearchParams();
  const active = TABS.find((t) => t.key === sp.get("tab")) ?? TABS[0];
  return (
    <>
      <PageHeader title="Notifications & offers" description="What customers are told about their account, memberships and orders — in their account, by email and by SMS — and promotional offers." />
      <div className="mb-6 flex flex-wrap gap-2" role="tablist" aria-label="Notification sections">
        {TABS.map((t) => (
          <Button key={t.key} role="tab" aria-selected={active.key === t.key} size="sm" className="rounded-full" variant={active.key === t.key ? "default" : "outline"}
            onClick={() => router.replace(`/admin/notifications?tab=${t.key}`, { scroll: false })}>{t.label}</Button>
        ))}
      </div>
      <active.Comp />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="notifications.manage"><Suspense fallback={null}><NotificationsPage /></Suspense></RequirePermission>;
}

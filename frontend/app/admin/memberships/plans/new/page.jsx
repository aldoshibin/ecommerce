"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { PlanForm } from "@/components/admin/memberships/PlanForm";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useApiQuery } from "@/hooks/useApiQuery";
import { productService } from "@/services/catalog.service";

function NewPlan() {
  const router = useRouter();
  const { data: options } = useApiQuery(productService.options);
  return (
    <>
      <PageHeader title="New membership plan" description="After creating it you can add category and product rules."
        actions={<Button asChild variant="outline"><Link href="/admin/memberships"><ArrowLeft /> All plans</Link></Button>} />
      {!options ? <Skeleton className="h-[600px]" />
        : <PlanForm gstRates={options.gst_rates} onSaved={(p) => router.replace(`/admin/memberships/plans/${p.id}`)} />}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="memberships.manage">
      <NewPlan />
    </RequirePermission>
  );
}

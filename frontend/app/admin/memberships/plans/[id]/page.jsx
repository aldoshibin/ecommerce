"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Trash2, Users } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { PlanForm } from "@/components/admin/memberships/PlanForm";
import { CategoryRulesCard, ProductRulesCard } from "@/components/admin/memberships/PlanRulesCards";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { categoryService, productService } from "@/services/catalog.service";
import { planAdminService } from "@/services/membership.service";

function EditPlan() {
  const { id } = useParams();
  const router = useRouter();
  const fetcher = useCallback(() => planAdminService.get(id), [id]);
  const { data, error } = useApiQuery(fetcher);
  const { data: options } = useApiQuery(productService.options);
  const { data: tree } = useApiQuery(categoryService.tree);
  // Every save returns the full plan; keep the latest and remount the form on plan saves.
  const [latest, setLatest] = useState(null);
  const [revision, setRevision] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const plan = latest ?? data;

  if (error) {
    return <EmptyState title="Plan not found" description={error}
      action={<Button asChild variant="outline"><Link href="/admin/memberships"><ArrowLeft /> All plans</Link></Button>} />;
  }
  if (!plan || !options || !tree) return <Skeleton className="h-[600px]" />;

  return (
    <>
      <PageHeader title={plan.name}
        description={`${plan.code} · ${plan.stats.active_members} active member${plan.stats.active_members === 1 ? "" : "s"} · ${formatMoney(plan.stats.revenue)} collected`}
        actions={<>
          <Button asChild variant="outline"><Link href={`/admin/memberships/members?plan_id=${plan.id}`}><Users /> Members</Link></Button>
          <Button asChild variant="outline"><Link href="/admin/memberships"><ArrowLeft /> All plans</Link></Button>
        </>} />
      <div className="grid gap-6">
        <PlanForm key={revision} plan={plan} gstRates={options.gst_rates} onSaved={(p) => { setLatest(p); setRevision((r) => r + 1); }} />
        <CategoryRulesCard plan={plan} tree={tree} onChanged={setLatest} />
        <ProductRulesCard plan={plan} onChanged={setLatest} />
      </div>
      <div className="mt-10 flex items-center justify-between rounded-xl border border-destructive/30 p-4">
        <div>
          <p className="font-medium">Delete plan</p>
          <p className="text-sm text-muted-foreground">Only possible while nobody has joined it. Otherwise mark it inactive.</p>
        </div>
        <Button variant="outline" className="text-destructive" onClick={() => setConfirm(true)}><Trash2 /> Delete</Button>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} destructive title={`Delete ${plan.name}?`} confirmLabel="Delete plan"
        onConfirm={async () => {
          try { await planAdminService.remove(plan.id); toast.success("Plan deleted"); router.replace("/admin/memberships"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="memberships.manage">
      <EditPlan />
    </RequirePermission>
  );
}

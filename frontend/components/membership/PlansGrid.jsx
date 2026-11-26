"use client";

import { useCallback, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { ROLES, useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { membershipService } from "@/services/membership.service";
import { PlanCard } from "./PlanCard";

const VERB = { join: "Join", renew: "Renew", upgrade: "Upgrade to" };

/**
 * Plans with the customer's quote for each, and the request flow.
 * Requests are created as "awaiting payment"; staff activate them once paid at the counter
 * (free plans activate straight away). `version` refetches when the parent's data changes.
 */
export function PlansGrid({ currentPlanId, onPurchased, version = 0 }) {
  const { user, status } = useAuth();
  const router = useRouter();
  const signedIn = !!user;
  const isCustomer = user?.role === ROLES.CUSTOMER;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fetcher = useCallback(() => membershipService.plans(), [user?.id, version]);
  const { data: plans, error, reload } = useApiQuery(fetcher, { enabled: status !== "loading" });
  const [choosing, setChoosing] = useState(null);

  const choose = (plan) => {
    if (!signedIn) {
      router.push("/login");
      return;
    }
    if (!isCustomer) {
      toast.info("Memberships are for customer accounts");
      return;
    }
    setChoosing(plan);
  };

  const confirm = async () => {
    try {
      const m = await membershipService.purchase(choosing.id);
      if (m.status === "active") toast.success(`Welcome to ${m.plan.name}! Your membership is active.`);
      else toast.success(`Request ${m.number} created. Pay ${formatMoney(m.amount_due)} at the counter to activate it.`);
      reload();
      onPurchased?.(m);
    } catch (err) {
      toast.error(apiErrorMessage(err));
      reload();
      throw err;
    }
  };

  if (error) return <EmptyState title="Couldn't load plans" description={error} />;
  if (!plans) return <div className="grid gap-6 md:grid-cols-3"><Skeleton className="h-96" /><Skeleton className="h-96" /><Skeleton className="h-96" /></div>;
  if (!plans.length) return <EmptyState title="No membership plans right now" description="Check back soon." />;

  const q = choosing?.quote;
  return (
    <>
      <div className="grid gap-6 pt-3 md:grid-cols-2 xl:grid-cols-3">
        {plans.map((p) => (
          <PlanCard key={p.id} plan={p} current={p.id === currentPlanId} signedOut={!signedIn} onChoose={choose} />
        ))}
      </div>
      <ConfirmDialog open={!!choosing} onOpenChange={(o) => !o && setChoosing(null)}
        title={choosing ? `${VERB[q?.action] ?? "Join"} ${choosing.name}?` : ""}
        confirmLabel={q && Number(q.amount_due) === 0 ? "Activate now" : "Request membership"}
        description={q && Number(q.amount_due) === 0 ? "This plan is free and starts straight away."
          : "We'll create a request. Pay at the store counter and staff will activate it — you'll get member prices from then on."}
        onConfirm={confirm}>
        {q && (
          <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1 rounded-lg border bg-muted/30 p-3 text-sm">
            <dt className="text-muted-foreground">Plan fee</dt><dd className="text-right tabular">{formatMoney(q.list_fee)}</dd>
            {Number(q.credit) > 0 && (<><dt className="text-muted-foreground">Credit from current plan</dt><dd className="text-right tabular">− {formatMoney(q.credit)}</dd></>)}
            <dt className="font-medium">You pay</dt><dd className="text-right font-semibold tabular">{formatMoney(q.amount_due)}</dd>
            {Number(q.amount_due) > 0 && (<><dt className="text-xs text-muted-foreground">of which GST</dt><dd className="text-right text-xs text-muted-foreground tabular">{formatMoney(q.fee_gst)}</dd></>)}
            {q.action === "renew" && <dd className="col-span-2 pt-1 text-xs text-muted-foreground">Your renewal starts the moment your current membership ends.</dd>}
          </dl>
        )}
      </ConfirmDialog>
    </>
  );
}

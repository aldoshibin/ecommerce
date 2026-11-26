"use client";

import { useState } from "react";
import { Check, Copy, Ticket } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { pricingService } from "@/services/pricing.service";

function CouponCard({ c }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(c.code);
      setCopied(true);
      toast.success(`${c.code} copied`);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.info(`Your code is ${c.code}`);
    }
  };
  const notes = [
    c.first_order_only && "First order only",
    c.plans.length ? `${c.plans.join(" / ")} members` : c.members_only && "Members only",
    c.restricted_to_items && "Selected items only",
    !c.combinable_with_membership && "Not combined with member discount",
    c.uses_left !== null && `${c.uses_left} use${c.uses_left === 1 ? "" : "s"} left`,
  ].filter(Boolean);
  return (
    <article aria-label={`Voucher ${c.code}`}
      className={cn("relative flex overflow-hidden rounded-2xl border bg-card shadow-xs", !c.usable && "opacity-75")}>
      <div className={cn("grid w-24 shrink-0 place-items-center border-r border-dashed", c.usable ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>
        <Ticket className="size-7" />
      </div>
      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-lg font-semibold">{c.summary}</p>
            {c.description && <p className="text-sm text-muted-foreground">{c.description}</p>}
          </div>
          <Button size="sm" variant="outline" className="font-mono" onClick={copy} aria-label={`Copy code ${c.code}`}>
            {copied ? <Check /> : <Copy />} {c.code}
          </Button>
        </div>
        {notes.length > 0 && <p className="text-xs text-muted-foreground">{notes.join(" · ")}</p>}
        <p className="text-xs text-muted-foreground">
          {c.starts_on && new Date(c.starts_on) > new Date() ? `From ${formatDate(c.starts_on)} · ` : ""}
          {c.expires_on ? `Valid until ${formatDate(c.expires_on)}` : "No expiry date"}
        </p>
        {!c.usable && c.reason && <p className="text-sm font-medium text-[oklch(0.5_0.13_60)]">{c.reason}</p>}
      </div>
    </article>
  );
}

export default function MyCouponsPage() {
  const { data, error } = useApiQuery(pricingService.myCoupons);
  return (
    <>
      <PageHeader title="My coupons" description="Apply a code at checkout. We check it again when you order, so the best price is always applied." />
      {error ? <EmptyState title="Couldn't load your coupons" description={error} />
        : !data ? <div className="grid gap-4 md:grid-cols-2"><Skeleton className="h-32" /><Skeleton className="h-32" /></div>
        : !data.length ? <EmptyState icon={Ticket} title="No coupons right now" description="New offers will show up here." />
        : <div className="grid gap-4 md:grid-cols-2">{data.map((c) => <CouponCard key={c.code} c={c} />)}</div>}
    </>
  );
}

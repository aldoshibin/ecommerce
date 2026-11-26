"use client";

import { useState } from "react";
import { CalendarClock, Clock, CreditCard, Crown, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { PlansGrid } from "@/components/membership/PlansGrid";
import { usePayment } from "@/components/payments/usePayment";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { paymentService } from "@/services/order.service";
import { KIND_LABEL, MEMBERSHIP_STATUS, discountLabel, membershipService } from "@/services/membership.service";

function Status({ m }) {
  const s = m.status === "active" && !m.is_current ? { tone: "info", label: "Starts later" } : MEMBERSHIP_STATUS[m.status];
  return <StatusBadge tone={s.tone}>{s.label}</StatusBadge>;
}

export default function MyMembershipPage() {
  const { data: me, error, reload } = useApiQuery(membershipService.me);
  const [version, setVersion] = useState(0);
  const [cancelling, setCancelling] = useState(false);
  const [paying, setPaying] = useState(false);
  const { pay, dialog } = usePayment();
  const payOnline = async () => {
    setPaying(true);
    try {
      const result = await pay(await paymentService.payMembership(me.pending.id));
      if (result.status === "paid") {
        toast.success("Payment received. Your membership is active!");
        refresh();
      } else if (result.status === "failed") toast.error(`Payment failed: ${result.message}`);
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setPaying(false);
    }
  };
  const refresh = () => {
    reload();
    setVersion((v) => v + 1);
  };

  if (error) return <EmptyState title="Couldn't load your membership" description={error} />;
  if (!me) return <Skeleton className="h-96" />;
  const cur = me.current;

  return (
    <>
      <PageHeader title="Membership" description="Your plan, its validity and your member savings." />

      <div className="grid gap-6 lg:grid-cols-2">
        {cur ? (
          <Card className="bg-gradient-to-br from-accent/60 to-card" data-testid="current-membership">
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Crown className="size-5 text-primary" /> {cur.plan.name}</CardTitle>
              <CardDescription>{cur.number} · {KIND_LABEL[cur.kind]}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <dl className="grid grid-cols-2 gap-4 text-sm">
                <div><dt className="text-xs text-muted-foreground">Valid from</dt><dd className="font-medium">{formatDate(cur.starts_at)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Valid until</dt><dd className="font-medium">{formatDate(cur.ends_at)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Days left</dt><dd className="font-medium tabular">{cur.days_left}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Member discount</dt><dd className="font-medium">{discountLabel(cur.plan.discount_type, cur.plan.discount_value)}</dd></div>
              </dl>
              {me.expiring_soon && (
                <p className="flex items-center gap-2 rounded-lg bg-warning/15 px-3 py-2 text-sm" role="status">
                  <CalendarClock className="size-4" /> Your membership ends soon. Renew below to keep your member prices.
                </p>
              )}
              {me.scheduled && (
                <p className="rounded-lg bg-secondary px-3 py-2 text-sm">
                  Renewal {me.scheduled.number} is paid and starts on {formatDate(me.scheduled.starts_at)}.
                </p>
              )}
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader>
              <CardTitle>You&apos;re not a member yet</CardTitle>
              <CardDescription>Pick a plan below. Member prices apply as soon as it&apos;s active.</CardDescription>
            </CardHeader>
          </Card>
        )}

        {me.pending && (
          <Card className="border-warning/40" data-testid="pending-membership">
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Clock className="size-5" /> Awaiting payment</CardTitle>
              <CardDescription>Pay online now, or quote <span className="font-mono font-medium text-foreground">{me.pending.number}</span> at the store counter.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 text-sm">
              <dl className="grid grid-cols-[1fr_auto] gap-y-1">
                <dt className="text-muted-foreground">{me.pending.plan.name} ({KIND_LABEL[me.pending.kind].toLowerCase()})</dt>
                <dd className="text-right tabular">{formatMoney(me.pending.list_fee)}</dd>
                {Number(me.pending.credit_applied) > 0 && (<><dt className="text-muted-foreground">Credit</dt><dd className="text-right tabular">− {formatMoney(me.pending.credit_applied)}</dd></>)}
                <dt className="font-medium">To pay</dt><dd className="text-right font-semibold tabular">{formatMoney(me.pending.amount_due)}</dd>
              </dl>
              <div className="flex flex-wrap gap-2">
                <Button onClick={payOnline} disabled={paying} data-testid="pay-membership">
                  {paying ? <Loader2 className="animate-spin" /> : <CreditCard />} Pay {formatMoney(me.pending.amount_due)} online
                </Button>
                <Button variant="outline" onClick={() => setCancelling(true)}>Cancel request</Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      <section className="mt-12" aria-labelledby="plans-heading">
        <h2 id="plans-heading" className="mb-4 text-lg font-semibold">{cur ? "Renew or upgrade" : "Choose a plan"}</h2>
        <PlansGrid currentPlanId={cur?.plan.id} version={version} onPurchased={refresh} />
      </section>

      {me.history.length > 0 && (
        <section className="mt-12" aria-labelledby="history-heading">
          <h2 id="history-heading" className="mb-4 text-lg font-semibold">History</h2>
          <div className="rounded-xl border bg-card">
            <Table aria-label="Membership history">
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-4">Number</TableHead><TableHead>Plan</TableHead><TableHead>Period</TableHead>
                  <TableHead>Paid</TableHead><TableHead className="pr-4">Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {me.history.map((m) => (
                  <TableRow key={m.id}>
                    <TableCell className="pl-4 font-mono text-xs">{m.number}</TableCell>
                    <TableCell>{m.plan.name} <span className="text-xs text-muted-foreground">· {KIND_LABEL[m.kind]}</span></TableCell>
                    <TableCell className="text-sm whitespace-nowrap">{m.starts_at ? `${formatDate(m.starts_at)} – ${formatDate(m.ends_at)}` : "—"}</TableCell>
                    <TableCell className="tabular">
                      {formatMoney(m.amount_paid)}
                      {Number(m.refund_amount) > 0 && <span className="block text-xs text-muted-foreground">{formatMoney(m.refund_amount)} refunded</span>}
                    </TableCell>
                    <TableCell className="pr-4"><Status m={m} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </section>
      )}

      <ConfirmDialog open={cancelling} onOpenChange={setCancelling} destructive title="Cancel this request?" confirmLabel="Cancel request"
        description="Nothing has been paid, so there's nothing to refund. You can request a plan again any time."
        onConfirm={async () => {
          try { await membershipService.cancelRequest(me.pending.id); toast.success("Request cancelled"); refresh(); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
      {dialog}
    </>
  );
}

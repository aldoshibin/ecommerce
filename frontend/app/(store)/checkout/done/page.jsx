"use client";

import { useCallback } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Clock, Package } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequireAuth } from "@/components/shared/RequireAuth";
import { ROLES } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { orderService } from "@/services/order.service";

function Done({ id }) {
  const fetcher = useCallback(() => orderService.get(id), [id]);
  const { data: o, error } = useApiQuery(fetcher);
  if (error) return <EmptyState title="Order not found" description={error} />;
  if (!o) return <Skeleton className="h-72 rounded-2xl" />;
  const paid = o.payment_status === "paid";
  const cod = o.payment_method === "cod";
  return (
    <div className="mx-auto grid max-w-xl gap-6 rounded-3xl border bg-card p-8 text-center" data-testid="order-done">
      {o.status === "pending"
        ? <Clock className="mx-auto size-14 text-[oklch(0.6_0.13_70)]" />
        : <CheckCircle2 className="mx-auto size-14 text-[oklch(0.55_0.13_155)]" />}
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{o.status === "pending" ? "Waiting for your payment" : "Thank you! Your order is confirmed."}</h1>
        <p className="mt-2 text-muted-foreground">
          Order <span className="font-mono font-semibold text-foreground" data-testid="order-number">{o.order_number}</span>
          {" · "}{formatMoney(o.grand_total)} {paid ? "paid" : cod ? "to pay on delivery" : ""}
        </p>
      </div>
      <p className="text-sm text-muted-foreground">
        {o.shipping_method === "pickup" ? "We'll let you know when it's ready to collect from the store."
          : `It will be delivered to ${o.shipping_address?.full_name}, ${o.shipping_address?.city}.`}
      </p>
      <div className="flex flex-wrap justify-center gap-3">
        <Button asChild><Link href={`/account/orders/${o.id}`}><Package /> View order</Link></Button>
        <Button asChild variant="outline"><Link href="/shop">Continue shopping</Link></Button>
      </div>
    </div>
  );
}

export default function OrderDonePage() {
  const id = Number(useSearchParams().get("order"));
  return (
    <div className="mx-auto max-w-7xl px-4 py-12 md:px-6">
      <RequireAuth roles={[ROLES.CUSTOMER]}>{id ? <Done id={id} /> : <EmptyState title="No order to show" />}</RequireAuth>
    </div>
  );
}

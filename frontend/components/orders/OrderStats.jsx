"use client";

import { Skeleton } from "@/components/ui/skeleton";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { orderService } from "@/services/order.service";

export function OrderStats() {
  const { data: s } = useApiQuery(orderService.stats);
  const items = [
    { label: "Orders", value: s?.total_orders },
    { label: "In progress", value: s?.active_orders },
    { label: "Delivered", value: s?.delivered_orders },
    { label: "Total spent", value: s && formatMoney(s.total_spent) },
    { label: "Total saved", value: s && formatMoney(s.total_saved) },
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5" aria-label="Order statistics" data-testid="order-stats">
      {items.map((i) => (
        <div key={i.label} className="rounded-xl border bg-card p-4">
          <dt className="text-xs text-muted-foreground">{i.label}</dt>
          <dd className="mt-1 text-lg font-semibold tabular">{i.value ?? <Skeleton className="h-6 w-12" />}</dd>
        </div>
      ))}
    </dl>
  );
}

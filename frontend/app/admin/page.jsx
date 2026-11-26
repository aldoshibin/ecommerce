"use client";

import { RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/layout/DashboardShell";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { orderAdminService } from "@/services/order.service";
import { inventoryService } from "@/services/purchasing.service";
import { reportService } from "@/services/report.service";
import { BarChart, RankBars, StatusBar } from "@/components/admin/reports/Charts";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

function StockAlert() {
  const { data } = useApiQuery(inventoryService.summary);
  if (!data || data.low_stock + data.out_of_stock === 0) return null;
  return (
    <Link href="/admin/inventory" data-testid="stock-alert"
      className="mb-6 flex items-center gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4 text-sm hover:bg-warning/15">
      <AlertTriangle className="size-5 shrink-0 text-[oklch(0.5_0.12_70)]" />
      <span><strong>{data.out_of_stock}</strong> out of stock and <strong>{data.low_stock}</strong> running low. Review inventory →</span>
    </Link>
  );
}

function OrderCounters() {
  const { data } = useApiQuery(orderAdminService.summary);
  const tiles = [
    { label: "To process", value: data?.to_process, href: "/admin/orders?status=confirmed" },
    { label: "Awaiting payment", value: data?.awaiting_payment, href: "/admin/orders?status=pending" },
    { label: "In transit", value: data?.in_transit, href: "/admin/orders?status=shipped" },
  ];
  return (
    <div className="mb-6 grid gap-3">
      {data?.needs_attention > 0 && (
        <Link href="/admin/orders?attention=true" className="flex items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm hover:bg-destructive/10" data-testid="attention-alert">
          <AlertTriangle className="size-5 shrink-0 text-destructive" />
          <span><strong>{data.needs_attention}</strong> order{data.needs_attention === 1 ? " needs" : "s need"} attention (payment received after cancellation). Review →</span>
        </Link>
      )}
      <dl className="grid grid-cols-3 gap-3" aria-label="Order work queue" data-testid="order-counters">
        {tiles.map((t) => (
          <Link key={t.label} href={t.href} className="rounded-xl border bg-card p-4 hover:shadow-sm">
            <dt className="text-xs text-muted-foreground">{t.label}</dt>
            <dd className="mt-1 text-xl font-semibold tabular">{t.value ?? "…"}</dd>
          </Link>
        ))}
      </dl>
    </div>
  );
}


function Stats() {
  const { data, error, loading, reload } = useApiQuery(reportService.dashboard);
  if (error) return <p className="mb-6 text-sm text-destructive">{error}</p>;
  if (!data) {
    return <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">{Array.from({ length: 14 }, (_, i) => <Skeleton key={i} className="h-[88px] rounded-xl" />)}</div>;
  }
  const { tiles, charts } = data;
  const show = (t) => (t.type === "money" ? formatMoney(t.value) : Number(t.value).toLocaleString("en-IN"));
  return (
    <>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-muted-foreground">Store at a glance</h2>
        <Button size="sm" variant="ghost" onClick={reload} disabled={loading} aria-label="Refresh figures">
          <RefreshCw className={loading ? "animate-spin" : ""} /> <span className="text-xs text-muted-foreground">as of {data.generated_at}</span>
        </Button>
      </div>
      <dl className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7" data-testid="dashboard-stats">
        {tiles.map((t) => {
          const body = (
            <>
              <dt className="text-xs text-muted-foreground">{t.label}</dt>
              <dd className="mt-1 truncate text-lg font-semibold tabular" data-testid={`stat-${t.key}`}>{show(t)}</dd>
              {t.hint && <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{t.hint}</p>}
            </>
          );
          return t.href
            ? <Link key={t.key} href={t.href} className="min-w-0 rounded-xl border bg-card p-3.5 hover:shadow-sm">{body}</Link>
            : <div key={t.key} className="min-w-0 rounded-xl border bg-card p-3.5">{body}</div>;
        })}
      </dl>
      {charts.sales_30_days && (
        <div className="mb-6 grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle>Sales, last 30 days</CardTitle><CardDescription>Confirmed orders by day, incl. GST</CardDescription></CardHeader>
            <CardContent><BarChart points={charts.sales_30_days} testId="sales-chart" /></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Orders by status</CardTitle><CardDescription>All time</CardDescription></CardHeader>
            <CardContent><StatusBar items={charts.order_status} testId="status-chart" /></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Top products</CardTitle><CardDescription>Last 30 days, by sales value</CardDescription></CardHeader>
            <CardContent><RankBars items={charts.top_products.map((p) => ({ ...p, note: `${p.units} sold` }))} testId="top-products" /></CardContent>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle>Sales by category</CardTitle><CardDescription>Last 30 days</CardDescription></CardHeader>
            <CardContent><RankBars items={charts.categories} testId="category-chart" /></CardContent>
          </Card>
        </div>
      )}
    </>
  );
}

export default function AdminDashboardPage() {
  const { user, hasPermission } = useAuth();
  const seesStock = ["inventory.manage", "purchases.manage", "products.manage"].some(hasPermission);
  const grouped = (user?.permissions ?? []).reduce((acc, code) => {
    const [mod] = code.split(".");
    (acc[mod] ||= []).push(code);
    return acc;
  }, {});

  return (
    <>
      <PageHeader title={`Hello, ${user.full_name.split(" ")[0]}`} description="Store administration" />
      <Stats />
      {hasPermission("orders.manage") && <OrderCounters />}
      {seesStock && <StockAlert />}
      <div className="grid gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Your access</CardTitle>
            <CardDescription>What the {user.role_name || user.role.replace("_", " ")} role can do. Every request is checked by the server.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            {Object.entries(grouped).map(([mod, codes]) => (
              <div key={mod}>
                <p className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{mod}</p>
                <div className="flex flex-wrap gap-1.5">
                  {codes.map((c) => (
                    <Badge key={c} variant="secondary">
                      {c}
                    </Badge>
                  ))}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

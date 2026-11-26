"use client";

import { Suspense, useCallback, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { BarChart3, Download, FileSpreadsheet, FileText, Loader2, Lock } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { BarChart, RankBars } from "@/components/admin/reports/Charts";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { reportService } from "@/services/report.service";

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Date-range shortcuts. These only pick the dates; the API does all the arithmetic. */
function presets() {
  const t = new Date();
  const y = t.getFullYear();
  const m = t.getMonth();
  const fyStart = m >= 3 ? y : y - 1;                                  // Indian financial year: April–March
  const back = (days) => { const d = new Date(t); d.setDate(d.getDate() - days); return d; };
  return [
    { key: "today", label: "Today", from: iso(t), to: iso(t) },
    { key: "7d", label: "Last 7 days", from: iso(back(6)), to: iso(t) },
    { key: "30d", label: "Last 30 days", from: iso(back(29)), to: iso(t) },
    { key: "month", label: "This month", from: iso(new Date(y, m, 1)), to: iso(t) },
    { key: "last_month", label: "Last month", from: iso(new Date(y, m - 1, 1)), to: iso(new Date(y, m, 0)) },
    { key: "fy", label: `FY ${fyStart}-${String(fyStart + 1).slice(2)}`, from: `${fyStart}-04-01`, to: iso(t) },
    { key: "last_fy", label: `FY ${fyStart - 1}-${String(fyStart).slice(2)}`, from: `${fyStart - 1}-04-01`, to: `${fyStart}-03-31` },
    { key: "year", label: "Calendar year", from: `${y}-01-01`, to: iso(t) },
  ];
}

function show(v, type) {
  if (v === null || v === undefined || v === "") return "";
  if (type === "money") return formatMoney(v);
  if (type === "percent") return `${v}%`;
  if (type === "number" && /^-?\d+(\.\d+)?$/.test(String(v))) return Number(v).toLocaleString("en-IN", { maximumFractionDigits: 3 });
  return String(v);
}

function ReportTable({ sec }) {
  const [all, setAll] = useState(false);
  const LIMIT = 150;
  const rows = all ? sec.rows : sec.rows.slice(0, LIMIT);
  const num = (c) => c.type !== "text";
  return (
    <section className="grid gap-2" aria-label={sec.title}>
      <h3 className="text-sm font-semibold">{sec.title}</h3>
      {sec.rows.length === 0 ? (
        <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">Nothing in this period.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full text-sm" data-testid={`report-table-${sec.title}`}>
            <thead className="bg-muted/50 text-xs text-muted-foreground">
              <tr>{sec.columns.map((c) => <th key={c.key} scope="col" className={cn("px-3 py-2 font-medium whitespace-nowrap", num(c) ? "text-right" : "text-left")}>{c.label}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="border-t">
                  {sec.columns.map((c, j) => (
                    <td key={c.key} className={cn("px-3 py-2", num(c) ? "text-right tabular whitespace-nowrap" : j === 0 ? "min-w-40" : "",
                      c.type === "money" && String(r[c.key]).startsWith("-") && "text-destructive",
                      (r.kind === "subtotal" || r.kind === "total") && "font-semibold", r.kind === "total" && "bg-primary/5")}>
                      {show(r[c.key], c.type)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            {sec.totals && (
              <tfoot>
                <tr className="border-t-2 bg-muted/40 font-semibold" data-testid="report-totals">
                  {sec.columns.map((c) => <td key={c.key} className={cn("px-3 py-2", num(c) && "text-right tabular whitespace-nowrap")}>{show(sec.totals[c.key], c.type)}</td>)}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
      {sec.rows.length > LIMIT && !all && (
        <Button variant="link" size="sm" className="justify-self-start" onClick={() => setAll(true)}>Show all {sec.rows.length} rows</Button>
      )}
      {sec.note && <p className="text-xs text-muted-foreground">{sec.note}</p>}
    </section>
  );
}

function ExportButtons({ reportKey, params }) {
  const [busy, setBusy] = useState(null);
  const go = async (fmt) => {
    setBusy(fmt);
    try {
      const name = await reportService.export(reportKey, fmt, params);
      toast.success(`Downloaded ${name}`);
    } catch (e) {
      toast.error(apiErrorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const btn = (fmt, label, Icon) => (
    <Button key={fmt} variant="outline" size="sm" onClick={() => go(fmt)} disabled={!!busy} data-testid={`export-${fmt}`}>
      {busy === fmt ? <Loader2 className="animate-spin" /> : <Icon />} {label}
    </Button>
  );
  return <div className="flex flex-wrap gap-2">{btn("pdf", "PDF", FileText)}{btn("xlsx", "Excel", FileSpreadsheet)}{btn("csv", "CSV", Download)}</div>;
}

function ReportView({ reportKey, params }) {
  const fetcher = useCallback(() => reportService.run(reportKey, params), [reportKey, params]);
  const { data, error, loading } = useApiQuery(fetcher);
  if (error) return <p className="rounded-lg border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive" role="alert">{error}</p>;
  if (!data) return <div className="grid gap-3"><Skeleton className="h-20" /><Skeleton className="h-64" /></div>;
  const chart = data.chart || [];
  const timeChart = data.key === "sales";
  return (
    <div className={cn("grid gap-5 transition-opacity", loading && "opacity-60")} data-testid="report-view">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="text-xs text-muted-foreground">Generated {data.generated_at} IST{data.with_profit ? "" : " · cost and profit hidden for your role"}</p>
        <ExportButtons reportKey={reportKey} params={params} />
      </div>
      {data.summary?.length > 0 && (
        <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" data-testid="report-summary">
          {data.summary.map((s) => (
            <div key={s.label} className="rounded-xl border bg-card p-3.5">
              <dt className="text-xs text-muted-foreground">{s.label}</dt>
              <dd className="mt-1 text-lg font-semibold tabular">{s.value == null ? "—" : show(s.value, s.type)}</dd>
            </div>
          ))}
        </dl>
      )}
      {chart.length > 0 && chart.some((c) => Number(c.value)) && (
        <Card><CardContent className="pt-6">
          {timeChart ? <BarChart points={chart} testId="report-chart" /> : <RankBars items={chart.slice(0, 10)} testId="report-chart" />}
        </CardContent></Card>
      )}
      {data.sections.map((sec) => <ReportTable key={sec.title} sec={sec} />)}
      {data.notes?.length > 0 && (
        <ul className="grid gap-1 text-xs text-muted-foreground">{data.notes.map((n) => <li key={n}>• {n}</li>)}</ul>
      )}
    </div>
  );
}

function ReportsPage() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { data: cat } = useApiQuery(reportService.catalogue);
  const ranges = useMemo(() => presets(), []);
  const key = sp.get("r") || "sales";
  const group = sp.get("group") || "day";
  const preset = sp.get("range") || (group === "day" ? "month" : group === "month" ? "fy" : "custom");
  const base = ranges.find((p) => p.key === preset);
  const dateFrom = sp.get("from") || base?.from || (group === "year" ? `${new Date().getFullYear() - 4}-01-01` : ranges[5].from);
  const dateTo = sp.get("to") || base?.to || iso(new Date());
  const params = useMemo(() => ({ date_from: dateFrom, date_to: dateTo, ...(key === "sales" ? { group } : {}) }), [dateFrom, dateTo, group, key]);

  const set = (patch) => {
    const q = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => (v ? q.set(k, v) : q.delete(k)));
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };
  const reports = cat?.reports ?? [];
  const current = reports.find((r) => r.key === key);

  return (
    <>
      <PageHeader title="Reports" description="Sales, GST, inventory and profit — calculated on the server from orders, invoices, purchases and the stock ledger." />
      <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <nav aria-label="Reports" className="grid content-start gap-1">
          {reports.map((r) => (
            <button key={r.key} type="button" onClick={() => set({ r: r.key })} aria-current={r.key === key ? "page" : undefined}
              className={cn("flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-muted", r.key === key && "bg-primary/10 font-medium text-primary")}>
              <BarChart3 className="size-4 shrink-0 opacity-70" />{r.title}
            </button>
          ))}
          {cat && !cat.can_view_profit && (
            <p className="mt-2 flex gap-2 rounded-lg bg-muted/60 p-3 text-xs text-muted-foreground"><Lock className="mt-0.5 size-3.5 shrink-0" />
              Purchases and profit & loss need the “View purchase value, profit and P&L” permission.</p>
          )}
        </nav>
        <div className="grid min-w-0 content-start gap-5">
          <div>
            <h2 className="text-lg font-semibold" data-testid="report-title">{current?.title ?? "…"}</h2>
            {current && <p className="text-sm text-muted-foreground">{current.description}</p>}
          </div>
          <div className="flex flex-wrap items-end gap-3 rounded-xl border bg-card p-3">
            <label className="grid gap-1 text-xs text-muted-foreground">Period
              <NativeSelect value={sp.get("from") ? "custom" : preset} onChange={(e) => set({ range: e.target.value === "custom" ? "custom" : e.target.value, from: "", to: "" })}
                className="w-44" aria-label="Period">
                {ranges.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
                <option value="custom">Custom dates</option>
              </NativeSelect>
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">From
              <Input type="date" value={dateFrom} max={dateTo} onChange={(e) => set({ from: e.target.value, to: dateTo, range: "custom" })} className="h-10 w-40" aria-label="From date" />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">To
              <Input type="date" value={dateTo} min={dateFrom} onChange={(e) => set({ to: e.target.value, from: dateFrom, range: "custom" })} className="h-10 w-40" aria-label="To date" />
            </label>
            {key === "sales" && (
              <div className="grid gap-1 text-xs text-muted-foreground">Show
                <div className="flex rounded-md border p-0.5" role="group" aria-label="Group by">
                  {[["day", "Daily"], ["month", "Monthly"], ["year", "Yearly"]].map(([g, l]) => (
                    <button key={g} type="button" aria-pressed={group === g} onClick={() => set({ group: g, range: "", from: "", to: "" })}
                      className={cn("rounded px-3 py-1.5 text-sm", group === g ? "bg-primary text-primary-foreground" : "text-foreground hover:bg-muted")}>{l}</button>
                  ))}
                </div>
              </div>
            )}
            {key === "inventory" && <p className="pb-2 text-xs text-muted-foreground">Stock levels are current; movements cover the period.</p>}
          </div>
          {current ? <ReportView key={key} reportKey={key} params={params} /> : cat && <p className="text-sm text-muted-foreground">This report isn&apos;t available to your role.</p>}
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="reports.view">
      <Suspense fallback={null}><ReportsPage /></Suspense>
    </RequirePermission>
  );
}

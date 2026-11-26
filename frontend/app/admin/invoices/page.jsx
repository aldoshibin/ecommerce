"use client";

import { useState } from "react";
import Link from "next/link";
import { Download, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { fulfilmentAdminService } from "@/services/fulfilment.service";

const TYPES = [{ value: "", label: "Invoices & credit notes" }, { value: "invoice", label: "Tax invoices" }, { value: "credit_note", label: "Credit notes" }];

function DownloadButton({ doc }) {
  const [busy, setBusy] = useState(false);
  return (
    <Button size="sm" variant="ghost" aria-label={`Download ${doc.number}`} disabled={busy} onClick={async (e) => {
      e.stopPropagation();
      setBusy(true);
      try { await fulfilmentAdminService.downloadInvoice(doc.id, doc.number); } catch (err) { toast.error(apiErrorMessage(err)); } finally { setBusy(false); }
    }}>{busy ? <Loader2 className="animate-spin" /> : <Download />} PDF</Button>
  );
}

function InvoicesPage() {
  const list = useListQuery(fulfilmentAdminService.invoices, { filters: { doc_type: "", date_from: "", date_to: "" } });
  const f = list.filters;
  const sums = list.data?.sums ?? {};
  const columns = [
    { key: "number", header: "Document", cell: (d) => (
      <div><StatusBadge tone={d.doc_type === "credit_note" ? "warning" : "info"} dot={false}>{d.doc_type === "credit_note" ? "Credit note" : "Invoice"}</StatusBadge>
        <p className="mt-1 font-mono text-xs">{d.number}</p></div>
    ) },
    { key: "date", header: "Date", cell: (d) => <span className="text-sm whitespace-nowrap">{formatDate(d.issued_at)}</span> },
    { key: "order", header: "Order", cell: (d) => <Link href={`/admin/orders/${d.order_id}`} className="font-mono text-sm text-primary hover:underline" onClick={(e) => e.stopPropagation()}>{d.order_number}</Link> },
    { key: "customer", header: "Customer", cell: (d) => <div className="text-sm"><p>{d.customer}</p>{d.customer_gstin && <p className="font-mono text-xs text-muted-foreground">{d.customer_gstin}</p>}</div> },
    { key: "supply", header: "Supply", cell: (d) => <span className="text-xs">{d.is_interstate ? "IGST" : "CGST+SGST"} · {d.place_of_supply}</span> },
    { key: "taxable", header: "Taxable", cell: (d) => <span className="tabular">{formatMoney(d.taxable_value)}</span> },
    { key: "gst", header: "GST", cell: (d) => <span className="tabular">{formatMoney(d.total_gst)}</span> },
    { key: "total", header: "Total", cell: (d) => <span className="font-medium tabular">{formatMoney(d.total_amount)}</span> },
    { key: "pdf", header: "", cell: (d) => <DownloadButton doc={d} /> },
  ];
  const tile = (label, v) => (
    <div className="rounded-xl border bg-card p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-lg font-semibold tabular">{v}</p></div>
  );
  return (
    <>
      <PageHeader title="Invoices" description="Every GST tax invoice and credit note, numbered without gaps per financial year. Totals follow the filters." />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="invoice-sums">
        {tile(`Invoices (${sums.invoice?.count ?? 0})`, formatMoney(sums.invoice?.total_amount ?? 0))}
        {tile("GST on invoices", formatMoney(sums.invoice?.total_gst ?? 0))}
        {tile(`Credit notes (${sums.credit_note?.count ?? 0})`, formatMoney(sums.credit_note?.total_amount ?? 0))}
        {tile("GST reversed", formatMoney(sums.credit_note?.total_gst ?? 0))}
      </div>
      <DataTable label="Invoices" columns={columns} list={list} searchPlaceholder="Number, order no., customer, GSTIN" emptyTitle="No documents"
        emptyDescription="Invoices are issued when orders are dispatched (Settings → Invoices)."
        filters={(
          <>
            <FilterSelect label="Type" value={f.doc_type} onChange={(v) => list.setFilter("doc_type", v)} options={TYPES} />
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">From
              <Input type="date" value={f.date_from} onChange={(e) => list.setFilter("date_from", e.target.value)} className="h-9 w-36" aria-label="Issued from" />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">To
              <Input type="date" value={f.date_to} onChange={(e) => list.setFilter("date_to", e.target.value)} className="h-9 w-36" aria-label="Issued to" />
            </label>
          </>
        )} />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission={["orders.manage", "reports.view"]} any><InvoicesPage /></RequirePermission>;
}

"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, Download, FileText, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { accountDocsService } from "@/services/fulfilment.service";

export default function MyInvoicesPage() {
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(null);
  const fetcher = useCallback(() => accountDocsService.documents({ page, page_size: 20 }), [page]);
  const { data, error } = useApiQuery(fetcher);
  return (
    <>
      <PageHeader title="Invoices" description="GST tax invoices for your orders, and credit notes for returns and cancellations." />
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : !data ? <Skeleton className="h-64 rounded-xl" /> : data.items.length === 0 ? (
        <EmptyState icon={FileText} title="No invoices yet" description="An invoice is issued when your order is dispatched." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="Invoices and credit notes">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Document</TableHead><TableHead>Date</TableHead><TableHead>Order</TableHead>
                <TableHead className="text-right">GST</TableHead><TableHead className="text-right">Amount</TableHead><TableHead className="pr-4" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((d) => (
                <TableRow key={d.id}>
                  <TableCell className="pl-4">
                    <StatusBadge tone={d.doc_type === "credit_note" ? "warning" : "info"} dot={false}>{d.doc_type === "credit_note" ? "Credit note" : "Tax invoice"}</StatusBadge>
                    <span className="mt-1 block font-mono text-xs">{d.number}</span>
                  </TableCell>
                  <TableCell className="text-sm whitespace-nowrap">{formatDate(d.issued_at)}</TableCell>
                  <TableCell><Link href={`/account/orders/${d.order_id}`} className="font-mono text-sm text-primary hover:underline">{d.order_number}</Link></TableCell>
                  <TableCell className="text-right tabular">{formatMoney(d.total_gst)}</TableCell>
                  <TableCell className="text-right font-medium tabular">{d.doc_type === "credit_note" ? "− " : ""}{formatMoney(d.total_amount)}</TableCell>
                  <TableCell className="pr-4 text-right">
                    <Button size="sm" variant="outline" disabled={busy === d.id} aria-label={`Download ${d.number}`} onClick={async () => {
                      setBusy(d.id);
                      try { await accountDocsService.download(d.id, d.number); } catch (err) { toast.error(apiErrorMessage(err)); } finally { setBusy(null); }
                    }}>{busy === d.id ? <Loader2 className="animate-spin" /> : <Download />} PDF</Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {data.pages > 1 && (
            <div className="flex items-center justify-end gap-2 border-t p-3 text-sm">
              <span className="text-muted-foreground">Page {data.page} of {data.pages}</span>
              <Button size="icon" variant="outline" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              <Button size="icon" variant="outline" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </div>
          )}
        </div>
      )}
    </>
  );
}

"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, IndianRupee, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/layout/DashboardShell";
import { PaymentDialog } from "@/components/admin/purchasing/PaymentDialog";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge, StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { INDIAN_STATES } from "@/lib/indian-states";
import { apiErrorMessage } from "@/lib/utils";
import { PAYMENT_MODES, PAYMENT_STATUS, PO_STATUS, supplierService } from "@/services/purchasing.service";
import { SupplierDialog } from "../SupplierDialog";

function Stat({ label, value, tone }) {
  return (
    <div className="rounded-xl border bg-card p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`tabular mt-1 text-xl font-semibold ${tone ?? ""}`}>{value}</p>
    </div>
  );
}

function SupplierDetail() {
  const { id } = useParams();
  const router = useRouter();
  const fetcher = useCallback(() => supplierService.get(id), [id]);
  const { data: s, error, reload } = useApiQuery(fetcher);
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [deleting, setDeleting] = useState(false);

  if (error) return <EmptyState title="Supplier not found" description={error} />;
  if (!s) return <Skeleton className="h-96" />;
  const owed = Number(s.balance.outstanding);

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="mb-2 -ml-2"><Link href="/admin/suppliers"><ArrowLeft /> Suppliers</Link></Button>
      <PageHeader
        title={s.name}
        description={`${s.code}${s.gstin ? ` · GSTIN ${s.gstin}` : ""} · ${INDIAN_STATES.find((x) => x.code === s.state_code)?.name ?? s.state_code}`}
        actions={
          <>
            <Button variant="outline" onClick={() => setEditing(true)}><Pencil /> Edit</Button>
            <Button variant="outline" onClick={() => setPaying(true)}><IndianRupee /> Record payment</Button>
            <Button asChild><Link href={`/admin/purchases/new?supplier=${s.id}`}><Plus /> New purchase order</Link></Button>
          </>
        }
      />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Opening balance" value={formatMoney(s.balance.opening_balance)} />
        <Stat label="Goods received" value={formatMoney(s.balance.purchased)} />
        <Stat label="Returned" value={formatMoney(s.balance.returned)} />
        <Stat label="Paid" value={formatMoney(s.balance.paid)} />
        <Stat label={owed < 0 ? "Advance with supplier" : "You owe"} value={formatMoney(Math.abs(owed))}
          tone={owed > 0 ? "text-destructive" : "text-[oklch(0.42_0.12_155)]"} />
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid gap-6">
          <Card>
            <CardHeader><CardTitle>Purchase orders</CardTitle></CardHeader>
            <CardContent className="px-0">
              {s.recent_orders.length === 0 ? <p className="px-6 text-sm text-muted-foreground">No purchase orders yet.</p> : (
                <Table aria-label="Supplier purchase orders">
                  <TableHeader><TableRow className="hover:bg-transparent">
                    <TableHead className="pl-6">Order</TableHead><TableHead>Date</TableHead><TableHead>Status</TableHead>
                    <TableHead>Total</TableHead><TableHead className="pr-6">Payment</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>
                    {s.recent_orders.map((po) => (
                      <TableRow key={po.id} className="cursor-pointer" onClick={() => router.push(`/admin/purchases/${po.id}`)}>
                        <TableCell className="pl-6 font-mono text-xs">{po.po_number}</TableCell>
                        <TableCell>{formatDate(po.order_date)}</TableCell>
                        <TableCell><StatusBadge tone={PO_STATUS[po.status].tone}>{PO_STATUS[po.status].label}</StatusBadge></TableCell>
                        <TableCell className="tabular">{formatMoney(po.total)}</TableCell>
                        <TableCell className="pr-6"><StatusBadge tone={PAYMENT_STATUS[po.payment_status].tone} dot={false}>{PAYMENT_STATUS[po.payment_status].label}</StatusBadge></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Payments</CardTitle></CardHeader>
            <CardContent className="px-0">
              {s.recent_payments.length === 0 ? <p className="px-6 text-sm text-muted-foreground">No payments recorded.</p> : (
                <Table aria-label="Supplier payments">
                  <TableHeader><TableRow className="hover:bg-transparent">
                    <TableHead className="pl-6">Payment</TableHead><TableHead>Date</TableHead><TableHead>Mode</TableHead>
                    <TableHead>Reference</TableHead><TableHead className="pr-6 text-right">Amount</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>
                    {s.recent_payments.map((p) => (
                      <TableRow key={p.id}>
                        <TableCell className="pl-6 font-mono text-xs">{p.payment_number}</TableCell>
                        <TableCell>{formatDate(p.paid_on)}</TableCell>
                        <TableCell>{PAYMENT_MODES.find((m) => m.value === p.mode)?.label.split(" (")[0]}</TableCell>
                        <TableCell className="text-muted-foreground">{p.reference_no || "—"}</TableCell>
                        <TableCell className="tabular pr-6 text-right">{formatMoney(p.amount)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>
        <Card className="self-start">
          <CardHeader><CardTitle className="flex items-center gap-2">Details <ActiveBadge active={s.is_active} /></CardTitle></CardHeader>
          <CardContent>
            <dl className="grid gap-3 text-sm">
              {[
                ["Contact", s.contact_person], ["Phone", s.phone], ["Email", s.email],
                ["Address", [s.address, s.city, s.pincode].filter(Boolean).join(", ")],
                ["Payment terms", `${s.payment_terms_days} days`], ["Notes", s.notes],
              ].map(([k, v]) => (
                <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd>{v || "—"}</dd></div>
              ))}
            </dl>
            <Button variant="ghost" size="sm" className="mt-4 -ml-2 text-destructive" onClick={() => setDeleting(true)}><Trash2 /> Delete supplier</Button>
          </CardContent>
        </Card>
      </div>
      {editing && <SupplierDialog supplier={s} onClose={() => setEditing(false)} onSaved={reload} />}
      {paying && <PaymentDialog supplier={s} onClose={() => setPaying(false)} onSaved={reload} />}
      <ConfirmDialog open={deleting} onOpenChange={setDeleting} destructive title={`Delete ${s.name}?`}
        description="Suppliers with orders or payments can't be deleted; mark them inactive instead." confirmLabel="Delete"
        onConfirm={async () => {
          try { await supplierService.remove(s.id); toast.success("Supplier deleted"); router.replace("/admin/suppliers"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return <RequirePermission permission="purchases.manage"><SupplierDetail /></RequirePermission>;
}

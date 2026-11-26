"use client";

import { useState } from "react";
import { Download, ExternalLink, FileText, Loader2, Package, Truck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { RETURN_STATUS, SHIPMENT_STATUS } from "@/services/fulfilment.service";

export function ShipmentStatusBadge({ status }) {
  const s = SHIPMENT_STATUS[status] ?? { label: status, tone: "muted" };
  return <StatusBadge tone={s.tone} className="whitespace-nowrap">{s.label}</StatusBadge>;
}

export function ReturnStatusBadge({ status }) {
  const s = RETURN_STATUS[status] ?? { label: status, tone: "muted" };
  return <StatusBadge tone={s.tone} className="whitespace-nowrap">{s.label}</StatusBadge>;
}

/** Delivery partner, tracking number (with the partner's tracking link) and every delivery update. */
export function ShipmentDetails({ shipment, deliveryDays }) {
  if (!shipment) return null;
  return (
    <div className="grid gap-4 text-sm" data-testid="shipment">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-full bg-primary/10 text-primary"><Truck className="size-5" /></span>
          <div>
            <p className="font-medium">{shipment.partner} · <span className="font-mono">{shipment.tracking_number}</span></p>
            <p className="text-xs text-muted-foreground">
              Shipped {formatDate(shipment.shipped_at)}
              {shipment.delivered_at ? ` · delivered ${formatDate(shipment.delivered_at)}`
                : shipment.expected_by ? ` · expected by ${formatDate(shipment.expected_by)}`
                  : deliveryDays ? ` · usually ${deliveryDays.min}–${deliveryDays.max} days` : ""}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <ShipmentStatusBadge status={shipment.status} />
          {shipment.tracking_url && (
            <Button asChild size="sm" variant="outline">
              <a href={shipment.tracking_url} target="_blank" rel="noopener noreferrer">Track <ExternalLink /></a>
            </Button>
          )}
        </div>
      </div>
      <ol className="grid gap-2.5 border-l pl-5" aria-label="Delivery updates">
        {[...shipment.events].reverse().map((e, i) => (
          <li key={`${e.at}-${i}`} className="relative">
            <span className="absolute top-1.5 -left-[1.6rem] size-2.5 rounded-full bg-primary ring-4 ring-background" />
            <p className="font-medium">{e.label}{e.location ? ` · ${e.location}` : ""}</p>
            <p className="text-xs text-muted-foreground">{formatDateTime(e.at)}</p>
            {e.note && <p className="text-muted-foreground">{e.note}</p>}
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Tax invoice and credit notes for an order, each downloadable as PDF. */
export function DocumentsList({ documents, onDownload, emptyText = "The invoice is issued when your order is dispatched." }) {
  const [busy, setBusy] = useState(null);
  if (!documents?.length) return <p className="text-sm text-muted-foreground">{emptyText}</p>;
  return (
    <ul className="grid gap-2" data-testid="documents">
      {documents.map((d) => (
        <li key={d.id} className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">
          <span className="flex items-center gap-2.5">
            <FileText className="size-4 text-muted-foreground" />
            <span>
              <span className="font-medium">{d.doc_type === "credit_note" ? "Credit note" : "Tax invoice"}</span>{" "}
              <span className="font-mono text-xs">{d.number}</span>
              <span className="block text-xs text-muted-foreground">{formatDate(d.issued_at)} · {formatMoney(d.total_amount)}{d.reason ? ` · ${d.reason}` : ""}</span>
            </span>
          </span>
          <Button size="sm" variant="ghost" aria-label={`Download ${d.number}`} disabled={busy === d.id} onClick={async () => {
            setBusy(d.id);
            try { await onDownload(d); } catch (err) { toast.error(apiErrorMessage(err)); } finally { setBusy(null); }
          }}>{busy === d.id ? <Loader2 className="animate-spin" /> : <Download />} PDF</Button>
        </li>
      ))}
    </ul>
  );
}

/** Compact list of returns on an order. */
export function ReturnsSummary({ returns, linkFor }) {
  if (!returns?.length) return null;
  return (
    <ul className="grid gap-2" data-testid="order-returns">
      {returns.map((r) => {
        const body = (
          <>
            <span className="flex items-center gap-2.5">
              <Package className="size-4 text-muted-foreground" />
              <span>
                <span className="font-mono text-xs font-medium">{r.number}</span> · {r.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}
                <span className="block text-xs text-muted-foreground">{r.reason_label} · refund {formatMoney(r.refund_amount)}</span>
              </span>
            </span>
            <ReturnStatusBadge status={r.status} />
          </>
        );
        return (
          <li key={r.id}>
            {linkFor ? <a href={linkFor(r)} className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm hover:bg-muted/50">{body}</a>
              : <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">{body}</div>}
          </li>
        );
      })}
    </ul>
  );
}

"use client";

import { Check, Circle, X } from "lucide-react";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { ProductImage } from "@/components/store/ProductCard";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDateTime, formatMoney, formatQty } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ORDER_STATUS, PAYMENT_STATUS, PAY_METHOD } from "@/services/order.service";

export function OrderStatusBadge({ status }) {
  const s = ORDER_STATUS[status] ?? { label: status, tone: "muted" };
  return <StatusBadge tone={s.tone} className="whitespace-nowrap">{s.label}</StatusBadge>;
}

export function PaymentStatusBadge({ status }) {
  const s = PAYMENT_STATUS[status] ?? { label: status, tone: "muted" };
  return <StatusBadge tone={s.tone} dot={false} className="whitespace-nowrap">{s.label}</StatusBadge>;
}

const TRACK = ["confirmed", "processing", "packed", "shipped", "out_for_delivery", "delivered"];
const PICKUP_TRACK = ["confirmed", "processing", "packed", "delivered"];

/** Progress tracker for the customer: where the order is in its journey. */
export function OrderTracker({ order }) {
  const steps = order.shipping_method === "pickup" ? PICKUP_TRACK : TRACK;
  const reached = new Set(order.history.map((h) => h.to));
  const stopped = ["cancelled", "returned", "refunded"].includes(order.status);
  const curIdx = steps.indexOf(order.status);
  const label = (s) => (order.shipping_method === "pickup" && s === "delivered" ? "Collected" : order.shipping_method === "pickup" && s === "packed" ? "Ready to collect" : ORDER_STATUS[s].label);
  if (order.status === "pending") return null;
  return (
    <ol className="grid gap-0 sm:flex sm:items-start" aria-label="Order progress" data-testid="tracker">
      {steps.map((s, i) => {
        const done = reached.has(s) || (curIdx >= 0 && i <= curIdx);
        const at = order.history.find((h) => h.to === s)?.at;
        return (
          <li key={s} className="flex gap-3 sm:flex-1 sm:flex-col sm:items-center sm:gap-2 sm:text-center" aria-current={order.status === s ? "step" : undefined}>
            <div className="flex flex-col items-center sm:w-full sm:flex-row">
              <span className={cn("hidden h-0.5 flex-1 sm:block", i === 0 ? "invisible" : done ? "bg-primary" : "bg-border")} />
              <span className={cn("grid size-7 shrink-0 place-items-center rounded-full border-2", done ? "border-primary bg-primary text-primary-foreground" : "bg-background")}>
                {done ? <Check className="size-4" /> : <Circle className="size-2 fill-border text-border" />}
              </span>
              <span className={cn("hidden h-0.5 flex-1 sm:block", i === steps.length - 1 ? "invisible" : done && i < curIdx ? "bg-primary" : "bg-border")} />
              <span className={cn("h-6 w-0.5 sm:hidden", i === steps.length - 1 ? "invisible" : done ? "bg-primary" : "bg-border")} />
            </div>
            <div className="pb-4 text-sm sm:pb-0">
              <p className={cn("font-medium", !done && "text-muted-foreground")}>{label(s)}</p>
              {at && <p className="text-xs text-muted-foreground">{formatDateTime(at)}</p>}
            </div>
          </li>
        );
      })}
      {stopped && (
        <li className="flex items-center gap-2 text-sm font-medium text-destructive sm:ml-4"><X className="size-4" /> {ORDER_STATUS[order.status].label}</li>
      )}
    </ol>
  );
}

/** Full status history (who changed what, when). */
export function OrderHistory({ history, staff = false }) {
  return (
    <ol className="grid gap-3 border-l pl-5" aria-label="Status history">
      {[...history].reverse().map((h, i) => (
        <li key={`${h.at}-${i}`} className="relative text-sm">
          <span className="absolute top-1.5 -left-[1.6rem] size-2.5 rounded-full bg-primary ring-4 ring-background" />
          <p className="font-medium">{h.label}</p>
          <p className="text-xs text-muted-foreground">{formatDateTime(h.at)}{staff ? ` · by ${h.by}` : ""}</p>
          {h.note && <p className="mt-0.5 text-muted-foreground">{h.note}</p>}
        </li>
      ))}
    </ol>
  );
}

export function OrderItems({ order, showCost = false }) {
  const inter = order.is_interstate;
  return (
    <div className="overflow-x-auto rounded-xl border">
      <Table aria-label="Order items">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="pl-4">Item</TableHead>
            <TableHead className="text-right">Qty</TableHead>
            <TableHead className="text-right">MRP</TableHead>
            <TableHead className="text-right">Price</TableHead>
            <TableHead className="text-right">Discounts</TableHead>
            <TableHead className="text-right">Taxable</TableHead>
            <TableHead className="text-right">{inter ? "IGST" : "CGST + SGST"}</TableHead>
            {showCost && <TableHead className="text-right">Cost</TableHead>}
            <TableHead className="pr-4 text-right">Total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {order.items.map((it) => (
            <TableRow key={it.id}>
              <TableCell className="min-w-56 pl-4 whitespace-normal">
                <div className="flex items-center gap-3">
                  <span className="size-10 shrink-0 rounded-md border bg-white p-0.5"><ProductImage image={it.image_url ? { thumb_url: it.image_url } : null} alt="" className="size-full" /></span>
                  <span>
                    <span className="block font-medium">{it.product_name}{it.variant_name ? ` – ${it.variant_name}` : ""}</span>
                    <span className="text-xs text-muted-foreground"><span className="font-mono">{it.sku}</span> · HSN {it.hsn_code} · GST {it.gst_rate}%</span>
                  </span>
                </div>
              </TableCell>
              <TableCell className="text-right tabular">{formatQty(it.quantity)}</TableCell>
              <TableCell className="text-right tabular text-muted-foreground">{formatMoney(it.unit_mrp)}</TableCell>
              <TableCell className="text-right tabular">{formatMoney(it.unit_sale_value)}</TableCell>
              <TableCell className="text-right tabular">
                {Number(it.membership_discount) + Number(it.voucher_discount) > 0 ? (
                  <span className="grid text-xs">
                    {Number(it.membership_discount) > 0 && <span>Member − {formatMoney(it.membership_discount)}</span>}
                    {Number(it.voucher_discount) > 0 && <span>Voucher − {formatMoney(it.voucher_discount)}</span>}
                  </span>
                ) : "—"}
              </TableCell>
              <TableCell className="text-right tabular">{formatMoney(it.taxable_value)}</TableCell>
              <TableCell className="text-right tabular">{formatMoney(it.gst_amount)}</TableCell>
              {showCost && <TableCell className="text-right tabular text-muted-foreground">{formatMoney(it.unit_purchase_cost)}</TableCell>}
              <TableCell className="pr-4 text-right font-medium tabular">{formatMoney(it.line_total)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function Row({ label, value, minus, strong, muted, testId }) {
  return (
    <div className={cn("flex justify-between gap-4 py-1", strong && "border-t pt-2.5 text-base font-semibold", muted && "text-muted-foreground")} data-testid={testId}>
      <dt>{label}</dt><dd className="tabular">{minus && Number(value) > 0 ? "− " : ""}{formatMoney(value)}</dd>
    </div>
  );
}

/** Totals exactly as saved on the order (never recalculated). */
export function OrderTotals({ order }) {
  const o = order;
  return (
    <dl className="text-sm" aria-label="Order totals">
      <Row label="Total MRP" value={o.total_mrp} muted />
      <Row label="Sale value" value={o.total_sale_value} />
      {Number(o.membership_discount) > 0 && <Row label={`Membership discount${o.membership?.plan_name ? ` (${o.membership.plan_name})` : ""}`} value={o.membership_discount} minus />}
      {Number(o.voucher_discount) > 0 && <Row label={`Voucher ${o.coupon_code ?? ""}`} value={o.voucher_discount} minus />}
      {o.is_interstate ? <Row label="IGST" value={o.igst} /> : (<><Row label="CGST" value={o.cgst} /><Row label="SGST" value={o.sgst} /></>)}
      <Row label="Shipping" value={o.shipping_charge} />
      {Number(o.shipping_discount) > 0 && <Row label="Free shipping" value={o.shipping_discount} minus />}
      {Number(o.round_off) !== 0 && <Row label="Round off" value={o.round_off} muted />}
      <Row label="Total" value={o.grand_total} strong testId="order-total" />
      {Number(o.amount_paid) > 0 && <Row label="Paid" value={o.amount_paid} muted />}
      {Number(o.amount_refunded) > 0 && <Row label="Refunded" value={o.amount_refunded} muted testId="order-refunded" />}
      <p className="pt-1 text-right text-[11px] text-muted-foreground">{o.is_interstate ? "Inter-state" : "Intra-state"} supply · place of supply {o.place_of_supply}</p>
    </dl>
  );
}

export function AddressBlock({ order }) {
  if (order.shipping_method === "pickup") return <p className="text-sm">Pick up from store</p>;
  const a = order.shipping_address;
  return (
    <address className="text-sm not-italic">
      <span className="font-medium">{a.full_name}</span><br />
      {[a.line1, a.line2, a.landmark].filter(Boolean).join(", ")}<br />
      {a.city}, {a.state} {a.pincode}<br />
      {a.phone}
    </address>
  );
}

export function PaymentsList({ order, staff = false }) {
  if (!order.payments.length && !order.refunds.length) return <p className="text-sm text-muted-foreground">No payments yet.</p>;
  return (
    <ul className="grid gap-2 text-sm" data-testid="payments">
      {order.payments.map((p) => (
        <li key={`p${p.id}`} className="flex items-start justify-between gap-3">
          <span className="min-w-0">
            <span className="font-medium">{p.gateway === "cod" ? "Cash on delivery" : PAY_METHOD[p.method] ?? "Online"}</span>
            <span className={cn("ml-2 text-xs", p.status === "captured" ? "text-[oklch(0.42_0.12_155)]" : p.status === "failed" ? "text-destructive" : "text-muted-foreground")}>
              {p.status === "captured" ? "Received" : p.status === "failed" ? "Failed" : "Started"}
            </span>
            <span className="block text-xs text-muted-foreground">{formatDateTime(p.at)}</span>
            {staff && p.gateway_payment_id && <span className="block font-mono text-[11px] break-all text-muted-foreground">{p.gateway_payment_id}</span>}
            {p.failure_reason && <span className="block text-xs text-destructive">{p.failure_reason}</span>}
          </span>
          <span className="tabular">{formatMoney(p.amount)}</span>
        </li>
      ))}
      {order.refunds.map((r) => (
        <li key={`r${r.id}`} className="flex items-start justify-between gap-3">
          <span>
            <span className="font-medium">Refund</span>
            <span className="ml-2 text-xs text-muted-foreground">{r.status === "processed" ? "Processed" : r.status === "pending" ? "In progress" : "Failed"}</span>
            <span className="block text-xs text-muted-foreground">{formatDateTime(r.at)} · {r.method === "gateway" ? "to the original payment method" : r.method.replace("_", " ")}{r.reference ? ` · ${r.reference}` : ""}</span>
            {r.reason && <span className="block text-xs text-muted-foreground">{r.reason}</span>}
          </span>
          <span className="tabular">− {formatMoney(r.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

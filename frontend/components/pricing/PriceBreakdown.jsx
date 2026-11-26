"use client";

import { AlertTriangle, BadgePercent, Crown, Truck } from "lucide-react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatMoney, formatQty } from "@/lib/format";
import { cn } from "@/lib/utils";

const SOURCE = { product: "product price", subcategory: "subcategory rule", category: "category rule", plan: "plan discount" };

function Row({ label, value, minus, strong, muted, hint, testId }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4 py-1", strong && "border-t pt-2.5 text-base font-semibold", muted && "text-muted-foreground")}
      data-testid={testId}>
      <dt>{label}{hint && <span className="block text-xs font-normal text-muted-foreground">{hint}</span>}</dt>
      <dd className="tabular whitespace-nowrap">{minus && Number(value) > 0 ? "− " : ""}{formatMoney(value)}</dd>
    </div>
  );
}

/**
 * Displays a quote from the pricing engine exactly as returned by the API: per-line MRP, sale value,
 * discounts and GST, then the order totals. Used by the staff calculator, cart, checkout and order pages.
 * `compact` hides the line table; `stacked` puts the notes above the totals (narrow side panels).
 */
export function PriceBreakdown({ quote, compact = false, stacked = false }) {
  if (!quote) return null;
  const t = quote.totals;
  const inter = quote.place_of_supply?.interstate ?? quote.interstate;
  const v = quote.voucher;
  const m = quote.membership;

  return (
    <div className="grid gap-5" aria-label="Price breakdown">
      {!compact && quote.lines.length > 0 && (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="Priced items">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Item</TableHead>
                <TableHead className="text-right">Qty</TableHead>
                <TableHead className="text-right">MRP</TableHead>
                <TableHead className="text-right">Sale value</TableHead>
                <TableHead className="text-right">Member disc.</TableHead>
                <TableHead className="text-right">Voucher disc.</TableHead>
                <TableHead className="text-right">Taxable</TableHead>
                <TableHead className="text-right">GST</TableHead>
                <TableHead className="pr-4 text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {quote.lines.map((l) => (
                <TableRow key={l.key} className={cn(l.above_mrp && "bg-destructive/5")}>
                  <TableCell className="min-w-56 pl-4 whitespace-normal">
                    <p className="font-medium">{l.label}</p>
                    <p className="text-xs text-muted-foreground">
                      <span className="font-mono">{l.sku}</span> · GST {l.gst_rate}% {l.price_includes_gst ? "incl." : "extra"}
                      {l.member_rule_source && ` · ${SOURCE[l.member_rule_source]}`}
                    </p>
                    {l.above_mrp && <p className="text-xs text-destructive">Above MRP: {formatMoney(l.unit_payable)} per unit</p>}
                    {!l.in_stock && <p className="text-xs text-destructive">Only {formatQty(l.available)} {l.unit} in stock</p>}
                  </TableCell>
                  <TableCell className="text-right tabular">{formatQty(l.quantity)}</TableCell>
                  <TableCell className="text-right tabular text-muted-foreground line-through decoration-muted-foreground/50">{formatMoney(l.mrp_total)}</TableCell>
                  <TableCell className="text-right tabular">{formatMoney(l.sale_value_total)}</TableCell>
                  <TableCell className="text-right tabular">{Number(l.membership_discount) ? `− ${formatMoney(l.membership_discount)}` : "—"}</TableCell>
                  <TableCell className="text-right tabular">{Number(l.voucher_discount) ? `− ${formatMoney(l.voucher_discount)}` : "—"}</TableCell>
                  <TableCell className="text-right tabular">{formatMoney(l.taxable_value)}</TableCell>
                  <TableCell className="text-right tabular">{formatMoney(l.gst_amount)}</TableCell>
                  <TableCell className="pr-4 text-right font-medium tabular">{formatMoney(l.line_total)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {(quote.issues?.length > 0 || quote.above_mrp?.length > 0) && (
        <ul className="grid gap-1 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm" role="alert">
          {quote.issues?.map((i) => <li key={`${i.variant_id}-${i.code}`} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />{i.message}</li>)}
          {quote.above_mrp?.length > 0 && (
            <li className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
              Some items would cost more than their MRP. They can&apos;t be sold at this price.</li>
          )}
        </ul>
      )}

      <div className={cn("grid gap-4", !stacked && "md:grid-cols-[minmax(0,1fr)_minmax(18rem,26rem)] md:items-start")}>
        <div className="grid gap-3 text-sm">
          {m && (
            <p className="flex items-start gap-2 rounded-lg bg-accent/60 px-3 py-2" data-testid="membership-note">
              <Crown className="mt-0.5 size-4 shrink-0 text-primary" />
              <span>
                {m.status === "replaced_by_voucher" ? `${m.plan_name} discount not applied — the voucher saves more`
                  : Number(m.discount) > 0 ? `${m.plan_name} member discount: ${formatMoney(m.discount)}` : `${m.plan_name} member — no member discount on these items`}
                {m.capped && <span className="block text-xs text-muted-foreground">Capped at {formatMoney(m.max_discount_per_order)} per order</span>}
              </span>
            </p>
          )}
          {v && (
            <p className={cn("flex items-start gap-2 rounded-lg px-3 py-2", v.status === "applied" ? "bg-[oklch(0.95_0.04_155)]" : "bg-muted")}
              data-testid="voucher-note" data-status={v.status}>
              <BadgePercent className="mt-0.5 size-4 shrink-0" />
              <span>
                <span className="font-mono font-medium">{v.code}</span>{" "}
                {v.status === "applied" ? (v.free_shipping ? "applied: free shipping" : `applied: ${formatMoney(v.discount)} off`) : "not applied"}
                {v.message && <span className="block text-xs text-muted-foreground">{v.message}</span>}
              </span>
            </p>
          )}
          {Number(t.shipping_charge) > 0 && Number(t.shipping_discount) === 0 && (
            <p className="flex items-center gap-2 text-xs text-muted-foreground"><Truck className="size-4" /> Shipping {formatMoney(t.shipping_charge)} incl. GST</p>
          )}
        </div>

        <dl className="rounded-xl border bg-card p-4 text-sm" aria-label="Order totals">
          <Row label="Total MRP" value={t.total_mrp} muted />
          <Row label="Sale value" value={t.total_sale_value} />
          {Number(t.membership_discount) > 0 && <Row label="Membership discount" value={t.membership_discount} minus testId="total-membership" />}
          {Number(t.voucher_discount) > 0 && <Row label="Voucher discount" value={t.voucher_discount} minus testId="total-voucher" />}
          <Row label="Taxable value" value={t.items_taxable_value} muted />
          {inter ? <Row label="IGST" value={t.igst} testId="total-igst" /> : (
            <>
              <Row label="CGST" value={t.cgst} testId="total-cgst" />
              <Row label="SGST" value={t.sgst} testId="total-sgst" />
            </>
          )}
          <Row label="Shipping" value={t.shipping_charge} hint={Number(t.shipping_charge) > 0 ? `incl. ${formatMoney(t.shipping_gst)} GST` : undefined} />
          {Number(t.shipping_discount) > 0 && <Row label="Free shipping" value={t.shipping_discount} minus />}
          {Number(t.round_off) !== 0 && <Row label="Round off" value={t.round_off} muted />}
          <Row label="Total payable" value={t.grand_total} strong testId="grand-total" />
          {Number(t.savings_vs_mrp) > 0 && (
            <p className="pt-2 text-right text-xs font-medium text-[oklch(0.42_0.12_155)]" data-testid="savings">You save {formatMoney(t.savings_vs_mrp)} on MRP</p>
          )}
          <p className="pt-1 text-right text-[11px] text-muted-foreground">
            {inter ? "Inter-state supply" : "Intra-state supply"} · GST included above
          </p>
        </dl>
      </div>
    </div>
  );
}

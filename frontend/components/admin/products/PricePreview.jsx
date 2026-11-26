"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Calculator } from "lucide-react";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { productService } from "@/services/catalog.service";

const MONEY_RE = /^\d+(\.\d{1,2})?$/;

/**
 * Live price breakdown from the server (the browser never does money arithmetic).
 * Re-queries 400 ms after the inputs stop changing.
 */
export function PricePreview({ sale_value, mrp, gst_rate, price_includes_gst, purchase_cost }) {
  const valid = MONEY_RE.test(String(sale_value ?? "")) && MONEY_RE.test(String(mrp ?? "")) && gst_rate !== "" && gst_rate != null;
  const key = JSON.stringify({ sale_value, mrp, gst_rate, price_includes_gst, purchase_cost: MONEY_RE.test(String(purchase_cost ?? "")) ? purchase_cost : null });
  const [debounced, setDebounced] = useState(key);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(key), 400);
    return () => clearTimeout(t);
  }, [key]);

  const fetcher = useCallback(() => productService.pricePreview(JSON.parse(debounced)), [debounced]);
  const { data, loading } = useApiQuery(fetcher, { enabled: valid });

  if (!valid) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
        <Calculator className="size-4" /> Enter sale value, MRP and GST to see what the customer pays.
      </div>
    );
  }
  const rows = data && [
    ["MRP", data.mrp],
    ["Sale value", data.sale_value],
    ["Taxable value", data.taxable_value],
    [`GST ${Number(data.gst_rate)}% (CGST ${formatMoney(data.cgst)} + SGST ${formatMoney(data.sgst)})`, data.gst_amount],
  ];
  return (
    <div className="rounded-lg border bg-muted/40 p-4 text-sm" aria-live="polite" data-testid="price-preview" aria-busy={loading}>
      {data && (
        <>
          <dl className="grid gap-1.5">
            {rows.map(([label, v]) => (
              <div key={label} className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="tabular">{formatMoney(v)}</dd>
              </div>
            ))}
            <div className="mt-1 flex justify-between gap-4 border-t pt-2 font-semibold">
              <dt>Customer pays</dt>
              <dd className="tabular" data-testid="customer-pays">{formatMoney(data.customer_pays)}</dd>
            </div>
            {Number(data.saving_vs_mrp) > 0 && (
              <p className="text-xs text-[oklch(0.42_0.12_155)]">{formatMoney(data.saving_vs_mrp)} ({data.saving_vs_mrp_pct}%) below MRP</p>
            )}
            {data.margin !== undefined && (
              <div className="mt-1 flex justify-between gap-4 border-t pt-2">
                <dt className="text-muted-foreground">Margin per unit (ex-GST)</dt>
                <dd className="tabular font-medium" data-testid="margin">{formatMoney(data.margin)}{data.margin_pct && ` · ${data.margin_pct}%`}</dd>
              </div>
            )}
          </dl>
          {data.warnings.length > 0 && (
            <ul className="mt-3 grid gap-1.5">
              {data.warnings.map((w) => (
                <li key={w} className="flex gap-2 text-xs text-destructive"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" /> {w}</li>
              ))}
            </ul>
          )}
        </>
      )}
      {!data && <p className="text-muted-foreground">Calculating…</p>}
    </div>
  );
}

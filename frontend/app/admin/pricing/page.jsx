"use client";

import { useEffect, useRef, useState } from "react";
import { Calculator, Loader2, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { PageHeader } from "@/components/layout/DashboardShell";
import { VariantPicker } from "@/components/admin/purchasing/VariantPicker";
import { PriceBreakdown } from "@/components/pricing/PriceBreakdown";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useAuth } from "@/context/AuthContext";
import { INDIAN_STATES } from "@/lib/indian-states";
import { apiErrorMessage } from "@/lib/utils";
import { customerAdminService } from "@/services/admin.service";
import { pricingService } from "@/services/pricing.service";

const STATES = [...INDIAN_STATES].sort((a, b) => a.name.localeCompare(b.name));

function CustomerPicker({ value, onChange }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  useEffect(() => {
    const term = q.trim();
    let alive = true;
    const t = setTimeout(() => {
      if (term.length < 2) return alive && setResults([]);
      customerAdminService
        .list({ q: term, page_size: 6 })
        .then((d) => alive && setResults(d.items))
        .catch(() => {});
      return undefined;
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  if (value) {
    return (
      <div
        className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
        data-testid="chosen-customer"
      >
        <span>
          <span className="font-medium">{value.full_name}</span>{" "}
          <span className="text-muted-foreground">{value.email}</span>
        </span>
        <Button
          type="button"
          size="icon"
          variant="ghost"
          aria-label="Price as a guest instead"
          onClick={() => onChange(null)}
        >
          <X />
        </Button>
      </div>
    );
  }
  return (
    <div className="relative">
      <Input
        id="calc_customer"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Guest — or search a customer"
        autoComplete="off"
      />
      {results.length > 0 && (
        <ul
          className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-md border bg-popover shadow-md"
          aria-label="Matching customers"
        >
          {results.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className="w-full px-3 py-2 text-left text-sm hover:bg-muted"
                onClick={() => {
                  onChange(c);
                  setQ("");
                  setResults([]);
                }}
              >
                <span className="font-medium">{c.full_name}</span>{" "}
                <span className="text-muted-foreground">{c.email}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Staff can price any basket exactly as checkout will — as a guest or as a given customer. */
function PriceCalculator() {
  const { hasPermission } = useAuth();
  const [items, setItems] = useState([]); // { variant_id, label, sku, unit, quantity }
  const [customer, setCustomer] = useState(null);
  const [code, setCode] = useState("");
  const [applied, setApplied] = useState("");
  const [state, setState] = useState("");
  const [quote, setQuote] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const valid = items.filter((i) => Number(i.quantity) > 0);
    const n = ++seq.current;
    const t = setTimeout(() => {
      if (!valid.length) {
        setQuote(null);
        return;
      }
      setBusy(true);
      pricingService
        .staffQuote({
          items: valid.map((i) => ({
            variant_id: i.variant_id,
            quantity: i.quantity,
          })),
          coupon_code: applied || null,
          customer_id: customer?.id ?? null,
          state_code: state || null,
        })
        .then((r) => {
          if (n === seq.current) {
            setQuote(r);
            setError(null);
          }
        })
        .catch((err) => {
          if (n === seq.current) setError(apiErrorMessage(err));
        })
        .finally(() => {
          if (n === seq.current) setBusy(false);
        });
    }, 250);
    return () => clearTimeout(t);
  }, [items, customer, applied, state]);

  const add = (v) =>
    setItems((list) =>
      list.some((i) => i.variant_id === v.variant_id)
        ? list
        : [
            ...list,
            {
              variant_id: v.variant_id,
              label: v.label,
              sku: v.sku,
              unit: v.unit,
              quantity: "1",
            },
          ],
    );
  const setQty = (id, quantity) =>
    setItems((list) =>
      list.map((i) => (i.variant_id === id ? { ...i, quantity } : i)),
    );

  return (
    <>
      <PageHeader
        title="Price calculator"
        description="Exactly what checkout will charge: membership, voucher, GST, shipping. Nothing is saved."
      />
      <div className="grid gap-6 2xl:grid-cols-[24rem_1fr] 2xl:items-start">
        <Card>
          <CardHeader>
            <CardTitle>Basket</CardTitle>
            <CardDescription>
              Add products, then choose who is buying and where it&apos;s
              delivered.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-5 lg:grid-cols-2 2xl:grid-cols-1">
            <div className="grid content-start gap-3">
              <VariantPicker
                label="Add product"
                placeholder="Search product or SKU…"
                onSelect={add}
                exclude={items.map((i) => i.variant_id)}
              />
              {items.length > 0 && (
                <ul className="grid gap-2" aria-label="Basket items">
                  {items.map((i) => (
                    <li
                      key={i.variant_id}
                      className="flex items-center gap-2 rounded-md border px-2 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">
                          {i.label}
                        </p>
                        <p className="font-mono text-xs text-muted-foreground">
                          {i.sku}
                        </p>
                      </div>
                      <Input
                        aria-label={`Quantity of ${i.label}`}
                        className="h-8 w-20 text-right"
                        inputMode="decimal"
                        value={i.quantity}
                        onChange={(e) =>
                          setQty(
                            i.variant_id,
                            e.target.value.replace(/[^\d.]/g, ""),
                          )
                        }
                      />
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label={`Remove ${i.label}`}
                        onClick={() =>
                          setItems((l) =>
                            l.filter((x) => x.variant_id !== i.variant_id),
                          )
                        }
                      >
                        <Trash2 />
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="grid content-start gap-5">
              {hasPermission("customers.manage") && (
                <div className="grid gap-1.5">
                  <Label htmlFor="calc_customer">Customer</Label>
                  <CustomerPicker value={customer} onChange={setCustomer} />
                  <p className="text-xs text-muted-foreground">
                    Uses their membership and voucher history.
                  </p>
                </div>
              )}
              <form
                className="grid gap-1.5"
                onSubmit={(e) => {
                  e.preventDefault();
                  setApplied(code.trim());
                }}
                aria-label="Voucher"
              >
                <Label htmlFor="calc_code">Voucher code</Label>
                <div className="flex gap-2">
                  <Input
                    id="calc_code"
                    value={code}
                    onChange={(e) => setCode(e.target.value.toUpperCase())}
                    placeholder="e.g. SAVE10"
                    autoComplete="off"
                  />
                  {applied ? (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => {
                        setApplied("");
                        setCode("");
                      }}
                    >
                      Remove
                    </Button>
                  ) : (
                    <Button
                      type="submit"
                      variant="outline"
                      disabled={!code.trim()}
                    >
                      Apply
                    </Button>
                  )}
                </div>
              </form>
              <div className="grid gap-1.5">
                <Label htmlFor="calc_state">Deliver to</Label>
                <NativeSelect
                  id="calc_state"
                  value={state}
                  onChange={(e) => setState(e.target.value)}
                >
                  <option value="">Store&apos;s own state (CGST + SGST)</option>
                  {STATES.map((s) => (
                    <option key={s.code} value={s.code}>
                      {s.name} ({s.code})
                    </option>
                  ))}
                </NativeSelect>
              </div>
            </div>
          </CardContent>
        </Card>

        <section aria-label="Result" aria-busy={busy} className="relative">
          {busy && (
            <Loader2
              className="absolute -top-8 right-0 size-5 animate-spin text-muted-foreground"
              aria-label="Calculating"
            />
          )}
          {error ? (
            <EmptyState
              title="Couldn't price this basket"
              description={error}
            />
          ) : quote ? (
            <PriceBreakdown quote={quote} />
          ) : (
            <EmptyState
              icon={Calculator}
              title="Add a product to start"
              description="The breakdown appears here as you build the basket."
            />
          )}
        </section>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission={["products.manage", "coupons.manage"]} any>
      <PriceCalculator />
    </RequirePermission>
  );
}

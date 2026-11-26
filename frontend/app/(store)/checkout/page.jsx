"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Banknote, CreditCard, Loader2, Lock, MapPin, Plus, Store, Truck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { AddressForm } from "@/app/account/addresses/AddressForm";
import { usePayment } from "@/components/payments/usePayment";
import { PriceBreakdown } from "@/components/pricing/PriceBreakdown";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequireAuth } from "@/components/shared/RequireAuth";
import { useCart } from "@/components/store/CartProvider";
import { ProductImage } from "@/components/store/ProductCard";
import { ROLES } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney, formatQty } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { addressService } from "@/services/address.service";
import { cartService, orderService } from "@/services/order.service";

function Choice({ name, value, checked, onChange, icon: Icon, title, description, children, testId }) {
  return (
    <label className={cn("flex cursor-pointer gap-3 rounded-xl border p-4 transition-colors", checked ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:border-foreground/30")}
      data-testid={testId}>
      <input type="radio" name={name} value={value} checked={checked} onChange={() => onChange(value)} className="mt-1 accent-[var(--primary)]" />
      <span className="grid gap-0.5 text-sm">
        <span className="flex items-center gap-2 font-medium">{Icon && <Icon className="size-4 text-muted-foreground" />}{title}</span>
        {description && <span className="text-muted-foreground">{description}</span>}
        {children}
      </span>
    </label>
  );
}

function Section({ step, title, children }) {
  return (
    <section className="rounded-2xl border bg-card p-5 sm:p-6" aria-labelledby={`step-${step}`}>
      <h2 id={`step-${step}`} className="mb-4 flex items-center gap-3 text-lg font-semibold">
        <span className="grid size-7 place-items-center rounded-full bg-primary text-sm text-primary-foreground">{step}</span>{title}
      </h2>
      {children}
    </section>
  );
}

function Checkout() {
  const router = useRouter();
  const cart = useCart();
  const { pay, dialog } = usePayment();
  const { data: opts, error: loadError, reload: reloadOptions } = useApiQuery(orderService.checkoutOptions);
  const [shippingSel, setShipping] = useState(null);
  const [addressSel, setAddressId] = useState(null);
  const [paymentSel, setPayment] = useState(null);
  const [methodSel, setMethod] = useState(null);
  const [adding, setAdding] = useState(false);
  const [note, setNote] = useState("");
  const [placing, setPlacing] = useState(false);

  // Explicit choices win; otherwise sensible defaults from the options.
  const shipping = shippingSel ?? (opts && !opts.shipping_methods.some((m) => m.code === "delivery") ? "pickup" : "delivery");
  const addressId = addressSel ?? (opts?.addresses.find((a) => a.is_default) ?? opts?.addresses[0])?.id ?? null;
  const payment = paymentSel ?? opts?.payment_methods[0]?.code ?? null;
  const methodId = shipping === "delivery" ? (methodSel ?? opts?.delivery_methods?.[0]?.id ?? null) : null;

  // The server re-prices whenever the destination or method changes (GST split and shipping depend on them).
  const quoteFetcher = useCallback(
    () => cartService.get({
      shipping_method: shipping,
      ...(shipping === "delivery" && addressId ? { address_id: addressId } : {}),
      ...(methodId ? { delivery_method_id: methodId } : {}),
    }),
    [shipping, addressId, methodId],
  );
  const { data: view, error: quoteError, reload: reprice } = useApiQuery(quoteFetcher, { enabled: !!opts });

  if (loadError || quoteError) return <EmptyState title="Checkout isn't available" description={loadError || quoteError} />;
  if (!opts || !view) return <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]"><Skeleton className="h-96 rounded-2xl" /><Skeleton className="h-96 rounded-2xl" /></div>;
  if (!view.items.length) {
    return <EmptyState title="Your cart is empty" description="Add something to your cart to check out." action={<Button asChild><Link href="/shop">Start shopping</Link></Button>} />;
  }

  const q = view.quote;
  const total = q.totals.grand_total;
  const cod = opts.payment_methods.find((m) => m.code === "cod");
  const codTooBig = cod?.max_order_value && Number(total) > Number(cod.max_order_value);
  const dlv = q.delivery;
  const codBlocked = shipping === "delivery" && (dlv?.method?.cod_allowed === false || dlv?.pincode?.cod_available === false);
  const codNote = codTooBig ? `Not available above ${formatMoney(cod.max_order_value)}`
    : dlv?.method?.cod_allowed === false ? `Not available with ${dlv.method.name}`
      : dlv?.pincode?.cod_available === false ? `Not available for PIN code ${dlv.pincode.pincode}` : null;
  const needsAddress = shipping === "delivery" && !addressId;
  const blocked = !q.can_checkout || needsAddress || !payment || (payment === "cod" && (codTooBig || codBlocked));

  const placeOrder = async () => {
    setPlacing(true);
    let order = null;
    try {
      order = await orderService.place({
        shipping_method: shipping, address_id: shipping === "delivery" ? addressId : null, payment_method: payment,
        delivery_method_id: methodId,
        expected_total: total, note: note.trim() || null,
      });
      cart.refresh().catch(() => {});
      if (order.payment_method === "cod") {
        router.replace(`/checkout/done?order=${order.id}`);
        return;
      }
      const session = await orderService.pay(order.id);
      const result = await pay(session);
      if (result.status === "paid") router.replace(`/checkout/done?order=${order.id}`);
      else {
        toast.error(result.status === "failed" ? `Payment failed: ${result.message}` : "Payment not completed",
          { description: `Your order is saved. Pay within ${opts.payment_window_minutes} minutes to confirm it.` });
        router.replace(`/account/orders/${order.id}`);
      }
    } catch (err) {
      if (order) {
        // The order is saved (and the cart emptied) but payment couldn't start, e.g. the gateway is unreachable.
        // Take the customer to the order, where "Pay now" retries, instead of leaving them on an empty checkout.
        toast.error("We couldn't start the payment", {
          description: `${apiErrorMessage(err)} Your order is saved — pay within ${opts.payment_window_minutes} minutes to confirm it.`,
        });
        router.replace(`/account/orders/${order.id}`);
        return;
      }
      const code = err?.response?.data?.code;
      toast.error(apiErrorMessage(err));
      if (code === "price_changed" || code === "cart_not_orderable" || code === "voucher_rejected") reprice();
      setPlacing(false);
    }
  };

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start">
      <div className="grid gap-6">
        <Section step={1} title="Delivery">
          {opts.shipping_methods.length > 1 && (
            <div className="mb-5 grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Shipping method">
              {opts.shipping_methods.map((m) => (
                <Choice key={m.code} name="shipping" value={m.code} checked={shipping === m.code} onChange={setShipping}
                  icon={m.code === "pickup" ? Store : Truck} title={m.label} description={m.description} testId={`ship-${m.code}`} />
              ))}
            </div>
          )}
          {shipping === "delivery" && (
            <div className="grid gap-3">
              {opts.addresses.length > 0 && (
                <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Delivery address">
                  {opts.addresses.map((a) => (
                    <Choice key={a.id} name="address" value={a.id} checked={addressId === a.id} onChange={setAddressId} icon={MapPin}
                      title={`${a.full_name}${a.label ? ` · ${a.label}` : ""}`} testId="address-choice">
                      <span className="text-muted-foreground">{[a.line1, a.line2, a.landmark].filter(Boolean).join(", ")}</span>
                      <span className="text-muted-foreground">{a.city}, {a.state} {a.pincode}</span>
                      <span className="text-muted-foreground">{a.phone}</span>
                    </Choice>
                  ))}
                </div>
              )}
              {adding || opts.addresses.length === 0 ? (
                <div className="rounded-xl border bg-muted/30 p-4">
                  <p className="mb-3 text-sm font-medium">Add a delivery address</p>
                  <AddressForm submitLabel="Save and use this address" onCancel={opts.addresses.length ? () => setAdding(false) : undefined}
                    onSubmit={async (values) => {
                      const a = await addressService.create(values);
                      toast.success("Address saved");
                      setAdding(false);
                      setAddressId(a.id);
                      reloadOptions();
                    }} />
                </div>
              ) : (
                <Button variant="outline" className="justify-self-start" onClick={() => setAdding(true)}><Plus /> Add a new address</Button>
              )}
            </div>
          )}
          {shipping === "delivery" && opts.delivery_methods.length > 1 && (
            <div className="mt-5 grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Delivery speed">
              {opts.delivery_methods.map((m) => (
                <Choice key={m.id} name="delivery-method" value={m.id} checked={methodId === m.id} onChange={setMethod} icon={Truck}
                  title={`${m.name} · ${Number(m.charge) ? formatMoney(m.charge) : "Free"}`} testId={`method-${m.code}`}
                  description={`${m.days_min === m.days_max ? `${m.days_min} day${m.days_min === 1 ? "" : "s"}` : `${m.days_min}–${m.days_max} days`}${m.free_above ? ` · free from ${formatMoney(m.free_above)}` : ""}`} />
              ))}
            </div>
          )}
          {shipping === "delivery" && dlv?.pincode && (
            <p className={cn("mt-4 flex items-center gap-2 text-sm", dlv.pincode.serviceable ? "text-muted-foreground" : "font-medium text-destructive")}
              data-testid="delivery-estimate" role={dlv.pincode.serviceable ? undefined : "alert"}>
              <Truck className="size-4" /> {dlv.pincode.message}
            </p>
          )}
          {shipping === "pickup" && <p className="text-sm text-muted-foreground">We&apos;ll let you know when your order is ready to collect. Bring your order number.</p>}
        </Section>

        <Section step={2} title="Payment">
          <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Payment method">
            {opts.payment_methods.map((m) => (
              <Choice key={m.code} name="payment" value={m.code} checked={payment === m.code} onChange={setPayment}
                icon={m.code === "cod" ? Banknote : CreditCard} title={m.label} description={m.description} testId={`pay-${m.code}`}>
                {m.code === "cod" && (codNote || m.max_order_value) && (
                  <span className={cn("text-xs", codNote ? "font-medium text-destructive" : "text-muted-foreground")}>
                    {codNote ?? `Up to ${formatMoney(m.max_order_value)}`}
                  </span>
                )}
              </Choice>
            ))}
          </div>
          {opts.payment_methods.length === 0 && <p className="text-sm text-destructive">No payment method is available right now.</p>}
          {payment === "online" && (
            <p className="mt-3 flex items-center gap-2 text-xs text-muted-foreground"><Lock className="size-3.5" /> Secure payment by {opts.gateway.gateway === "razorpay" ? "Razorpay" : "the test gateway"}. You have {opts.payment_window_minutes} minutes to pay after placing the order.</p>
          )}
        </Section>

        <Section step={3} title="Review your order">
          <ul className="divide-y" aria-label="Items">
            {q.lines.map((l) => (
              <li key={l.variant_id} className="flex items-center gap-3 py-3 text-sm">
                <span className="size-12 shrink-0 rounded-lg border bg-white p-1"><ProductImage image={l.image_url ? { thumb_url: l.image_url } : null} alt="" className="size-full" /></span>
                <span className="flex-1">
                  <span className="block font-medium">{l.label}</span>
                  <span className="text-muted-foreground">{formatQty(l.quantity)} × {formatMoney(l.unit_sale_value)}</span>
                  {!l.in_stock && <span className="block text-destructive">Only {formatQty(l.available)} in stock</span>}
                </span>
                <span className="font-medium tabular">{formatMoney(l.line_total)}</span>
              </li>
            ))}
          </ul>
          <div className="mt-4 grid gap-1.5">
            <Label htmlFor="note">Note for the store (optional)</Label>
            <Textarea id="note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={2} placeholder="e.g. Call before delivery" />
          </div>
          <p className="mt-3 text-sm"><Link href="/cart" className="text-primary hover:underline">Edit cart or voucher</Link></p>
        </Section>
      </div>

      <aside className="grid gap-4 rounded-2xl border bg-card p-5 lg:sticky lg:top-24" aria-label="Price details">
        <h2 className="text-lg font-semibold">Price details</h2>
        <PriceBreakdown quote={q} compact stacked />
        {needsAddress && <p className="text-sm text-destructive">Choose a delivery address</p>}
        <Button size="lg" onClick={placeOrder} disabled={blocked || placing} data-testid="place-order">
          {placing && <Loader2 className="animate-spin" />}
          {payment === "online" ? `Place order & pay ${formatMoney(total)}` : `Place order · ${formatMoney(total)}`}
        </Button>
        <p className="text-xs text-muted-foreground">Prices and stock are checked again when you place the order.</p>
      </aside>
      {dialog}
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-8 md:px-6">
      <h1 className="mb-6 text-2xl font-semibold tracking-tight sm:text-3xl">Checkout</h1>
      <RequireAuth roles={[ROLES.CUSTOMER]}><Checkout /></RequireAuth>
    </div>
  );
}

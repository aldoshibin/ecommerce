"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, BadgePercent, Crown, Loader2, ShoppingBag, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { PriceBreakdown } from "@/components/pricing/PriceBreakdown";
import { EmptyState } from "@/components/shared/EmptyState";
import { QtyStepper } from "@/components/store/AddToCart";
import { useCart } from "@/components/store/CartProvider";
import { ProductImage } from "@/components/store/ProductCard";
import { formatMoney, formatQty } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { cartService } from "@/services/order.service";

function useGuestQuote(items, enabled) {
  const [state, setState] = useState({ key: null, quote: null });
  const key = JSON.stringify(items);
  const wanted = enabled && items.length > 0;
  useEffect(() => {
    if (!wanted) return undefined;
    let alive = true;
    cartService.guest(JSON.parse(key)).then((r) => alive && setState({ key, quote: r.quote })).catch(() => {});
    return () => {
      alive = false;
    };
  }, [key, wanted]);
  // keep showing the last quote while a new one loads (quantities change one step at a time)
  return wanted ? state.quote : null;
}

function CartLine({ line, onQty, onRemove, busy }) {
  const qty = Number(line.quantity);
  const saved = Number(line.membership_discount) + Number(line.voucher_discount);
  return (
    <li className="grid grid-cols-[4.5rem_1fr] gap-4 py-5 sm:grid-cols-[6rem_1fr_auto]" data-testid="cart-line">
      <Link href={`/product/${line.slug}`} className="block aspect-square rounded-xl border bg-white p-1.5">
        <ProductImage image={line.image_url ? { thumb_url: line.image_url } : null} alt="" className="size-full" />
      </Link>
      <div className="grid content-start gap-1">
        <Link href={`/product/${line.slug}`} className="leading-snug font-medium hover:underline">{line.product_name ?? line.label}</Link>
        {line.variant_name && <p className="text-sm text-muted-foreground">{line.variant_name}</p>}
        <p className="text-sm tabular">
          {formatMoney(line.unit_sale_value)}
          {Number(line.unit_mrp) > Number(line.unit_sale_value) && (
            <span className="ml-2 text-muted-foreground line-through decoration-muted-foreground/50">{formatMoney(line.unit_mrp)}</span>
          )}
          <span className="ml-2 text-xs text-muted-foreground">GST {line.gst_rate}% {line.price_includes_gst ? "incl." : "extra"}</span>
        </p>
        {Number(line.membership_discount) > 0 && (
          <p className="flex items-center gap-1.5 text-xs font-medium text-primary"><Crown className="size-3.5" /> Member discount {formatMoney(line.membership_discount)}</p>
        )}
        {Number(line.voucher_discount) > 0 && (
          <p className="flex items-center gap-1.5 text-xs font-medium text-[oklch(0.42_0.12_155)]"><BadgePercent className="size-3.5" /> Voucher {formatMoney(line.voucher_discount)}</p>
        )}
        {!line.in_stock && (
          <p className="text-sm font-medium text-destructive" role="alert">
            {Number(line.available) > 0 ? `Only ${formatQty(line.available)} left — reduce the quantity to continue` : "Out of stock — remove it to continue"}
          </p>
        )}
        <div className="mt-2 flex items-center gap-3">
          <QtyStepper size="sm" value={qty} min={1} max={999} disabled={busy} label={`Quantity of ${line.label}`} onChange={(n) => onQty(line.variant_id, n)} />
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => onRemove(line.variant_id)} disabled={busy}
            aria-label={`Remove ${line.label}`}><Trash2 /> Remove</Button>
        </div>
      </div>
      <div className="col-start-2 text-left sm:col-start-3 sm:text-right">
        <p className="font-semibold tabular">{formatMoney(line.line_total)}</p>
        {saved > 0 && <p className="text-xs text-muted-foreground line-through tabular">{formatMoney(line.sale_value_total)}</p>}
      </div>
    </li>
  );
}

function VoucherBox({ code }) {
  const { applyCoupon, removeCoupon } = useCart();
  const [value, setValue] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  if (code) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-xl border border-dashed border-primary/40 bg-primary/5 px-4 py-3 text-sm">
        <span className="flex items-center gap-2"><BadgePercent className="size-4 text-primary" /> Voucher <span className="font-mono font-semibold" data-testid="applied-voucher">{code}</span></span>
        <Button variant="ghost" size="sm" onClick={async () => { try { await removeCoupon(); } catch (e) { toast.error(apiErrorMessage(e)); } }}><X /> Remove</Button>
      </div>
    );
  }
  return (
    <form className="grid gap-1.5" onSubmit={async (e) => {
      e.preventDefault();
      if (!value.trim()) return;
      setBusy(true);
      setError(null);
      try {
        await applyCoupon(value.trim());
        setValue("");
        toast.success("Voucher applied");
      } catch (err) {
        setError(err?.response?.data?.errors?.[0]?.message || apiErrorMessage(err));
      } finally {
        setBusy(false);
      }
    }}>
      <label htmlFor="voucher" className="text-sm font-medium">Have a voucher?</label>
      <div className="flex gap-2">
        <Input id="voucher" value={value} onChange={(e) => setValue(e.target.value.toUpperCase())} placeholder="Enter code" className="font-mono uppercase"
          aria-invalid={!!error} aria-describedby={error ? "voucher-error" : undefined} autoComplete="off" />
        <Button type="submit" variant="outline" disabled={busy || !value.trim()}>{busy && <Loader2 className="animate-spin" />} Apply</Button>
      </div>
      {error && <p id="voucher-error" className="text-sm text-destructive" role="alert">{error}</p>}
      <Link href="/account/coupons" className="text-xs text-primary hover:underline">See vouchers available to you</Link>
    </form>
  );
}

export default function CartPage() {
  const cart = useCart();
  const guestQuote = useGuestQuote(cart.guestItems, cart.mode === "guest");
  const quote = cart.mode === "account" ? cart.server?.quote : guestQuote;
  const empty = cart.mode === "account" ? (cart.server?.items.length ?? 0) === 0 : cart.guestItems.length === 0;

  let body;
  if (!cart.ready) {
    body = <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]"><Skeleton className="h-72 rounded-2xl" /><Skeleton className="h-72 rounded-2xl" /></div>;
  } else if (cart.mode === "staff") {
    body = <EmptyState icon={ShoppingBag} title="Carts are for customer accounts" description="Sign in with a customer account to shop." />;
  } else if (empty) {
    body = (
      <EmptyState icon={ShoppingBag} title="Your cart is empty" description="Find something you like and add it here."
        action={<Button asChild><Link href="/shop">Start shopping</Link></Button>} />
    );
  } else if (!quote) {
    body = <Skeleton className="h-72 rounded-2xl" />;
  } else {
    const t = quote.totals;
    const problems = quote.out_of_stock?.length > 0 || quote.issues?.length > 0;
    body = (
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start">
        <section aria-label="Items in your cart" className="rounded-2xl border bg-card px-4 sm:px-6">
          <ul className="divide-y">
            {quote.lines.map((l) => (
              <CartLine key={l.variant_id} line={l} busy={cart.busy} onQty={(v, n) => cart.setQty(v, n)} onRemove={(v) => cart.remove(v)} />
            ))}
          </ul>
        </section>
        <aside className="grid gap-4 lg:sticky lg:top-24" aria-label="Order summary">
          <div className="grid gap-4 rounded-2xl border bg-card p-5">
            <h2 className="text-lg font-semibold">Order summary</h2>
            {cart.mode === "account" ? <VoucherBox code={cart.server.coupon_code} />
              : <p className="text-sm text-muted-foreground"><Link href="/login?next=/cart" className="font-medium text-primary hover:underline">Sign in</Link> to use vouchers and member prices.</p>}
            <PriceBreakdown quote={quote} compact stacked />
            {problems && <p className="text-sm text-destructive" role="alert">Fix the items marked above to continue.</p>}
            {cart.mode === "account" ? (
              <Button asChild size="lg" className={cn(problems && "pointer-events-none opacity-50")} aria-disabled={problems} data-testid="go-checkout">
                <Link href="/checkout" tabIndex={problems ? -1 : undefined}>Checkout · {formatMoney(t.grand_total)} <ArrowRight /></Link>
              </Button>
            ) : (
              <Button asChild size="lg"><Link href="/login?next=/checkout">Sign in to check out <ArrowRight /></Link></Button>
            )}
          </div>
          {Number(t.shipping_total) > 0 && <p className="px-1 text-xs text-muted-foreground">Shipping is calculated for your address at checkout. Store pickup is free.</p>}
        </aside>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 md:px-6">
      <h1 className="mb-6 text-2xl font-semibold tracking-tight sm:text-3xl">Your cart</h1>
      {body}
    </div>
  );
}

"use client";

import { useState } from "react";
import { Loader2, Minus, Plus, ShoppingCart, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useCart } from "./CartProvider";

export function QtyStepper({ value, onChange, min = 1, max, disabled, label = "Quantity", className, size = "md" }) {
  const h = size === "sm" ? "h-8" : "h-10";
  return (
    <div className={cn("inline-flex items-center rounded-full border bg-background", h, className)} role="group" aria-label={label}>
      <Button type="button" variant="ghost" size="icon" className={cn("rounded-full", size === "sm" ? "size-8" : "size-10")} aria-label="Decrease quantity"
        disabled={disabled || value <= min} onClick={() => onChange(value - 1)}><Minus /></Button>
      <span className="min-w-8 text-center text-sm font-medium tabular" aria-live="polite" data-testid="qty">{value}</span>
      <Button type="button" variant="ghost" size="icon" className={cn("rounded-full", size === "sm" ? "size-8" : "size-10")} aria-label="Increase quantity"
        disabled={disabled || (max !== undefined && value >= max)} onClick={() => onChange(value + 1)}><Plus /></Button>
    </div>
  );
}

/** Product page: quantity + Add to cart + Buy now. Stock and price are checked again by the server. */
export function ProductBuyBox({ variant, name }) {
  const { add, quantityOf, busy } = useCart();
  const [qty, setQty] = useState(1);
  const [action, setAction] = useState(null);
  const out = variant.availability.status === "out_of_stock";
  const inCart = quantityOf(variant.id);
  const go = async (goToCart) => {
    setAction(goToCart ? "buy" : "add");
    await add(variant.id, qty, { name, goToCart });
    setAction(null);
  };
  if (out) {
    return <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">This item is out of stock right now. Save it to your wishlist and check back soon.</p>;
  }
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <QtyStepper value={qty} onChange={setQty} max={99} />
        {inCart > 0 && <span className="text-sm text-muted-foreground" data-testid="in-cart">{inCart} in your cart</span>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Button size="lg" onClick={() => go(false)} disabled={busy} data-testid="add-to-cart">
          {action === "add" ? <Loader2 className="animate-spin" /> : <ShoppingCart />} Add to cart
        </Button>
        <Button size="lg" variant="outline" onClick={() => go(true)} disabled={busy} data-testid="buy-now">
          {action === "buy" ? <Loader2 className="animate-spin" /> : <Zap />} Buy now
        </Button>
      </div>
    </div>
  );
}

/** Compact "Add" on product cards (adds the card's cheapest option). */
export function CardAddButton({ product }) {
  const { add, quantityOf, setQty, busy } = useCart();
  const [working, setWorking] = useState(false);
  const qty = quantityOf(product.variant_id);
  if (product.availability.status === "out_of_stock") return null;
  if (qty > 0) {
    return (
      <QtyStepper size="sm" value={qty} min={0} disabled={busy} label={`Quantity of ${product.name} in cart`} className="relative z-10 w-full justify-between"
        onChange={(n) => setQty(product.variant_id, n)} />
    );
  }
  return (
    <Button size="sm" variant="outline" className="relative z-10 rounded-full" disabled={working} aria-label={`Add ${product.name} to cart`}
      onClick={async () => { setWorking(true); await add(product.variant_id, 1, { name: product.name }); setWorking(false); }}>
      {working ? <Loader2 className="animate-spin" /> : <Plus />} Add
    </Button>
  );
}

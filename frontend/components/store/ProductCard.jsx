"use client";

import Link from "next/link";
import { Crown, GitCompare, Heart, ImageOff, Star } from "lucide-react";
import { toast } from "sonner";
import { Skeleton } from "@/components/ui/skeleton";
import { compareList } from "@/lib/local-list";
import { formatMoney, mediaUrl } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useStore } from "./StoreProvider";
import { CardAddButton } from "./AddToCart";

export function Stars({ value, count, size = "sm", className }) {
  const v = Number(value || 0);
  return (
    <span className={cn("inline-flex items-center gap-1", className)} aria-label={`Rated ${value} out of 5${count != null ? ` from ${count} review${count === 1 ? "" : "s"}` : ""}`}>
      <span className="flex" aria-hidden>
        {[1, 2, 3, 4, 5].map((i) => (
          <Star key={i} className={cn(size === "sm" ? "size-3.5" : "size-5", i <= Math.round(v) ? "fill-[oklch(0.78_0.15_75)] text-[oklch(0.78_0.15_75)]" : "text-muted-foreground/40")} />
        ))}
      </span>
      {count != null && <span className="text-xs text-muted-foreground tabular" aria-hidden>({count})</span>}
    </span>
  );
}

const STOCK_TONE = {
  in_stock: "text-[oklch(0.45_0.12_155)]",
  low_stock: "text-[oklch(0.55_0.15_55)]",
  out_of_stock: "text-muted-foreground",
};

export function StockBadge({ availability, className }) {
  return <span className={cn("text-xs font-medium whitespace-nowrap", STOCK_TONE[availability.status], className)} data-testid="stock">{availability.label}</span>;
}

/** Price as the server worked it out: what this shopper pays (GST included), MRP struck through, member price. */
export function PriceBlock({ price, from = false, size = "md", unitLabel }) {
  const big = size === "lg";
  return (
    <div className="grid gap-1" data-testid="price">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className={cn("font-semibold tracking-tight tabular", big ? "text-3xl" : "text-lg")} data-testid="pays">
          {from && <span className="text-xs font-normal text-muted-foreground">from </span>}{formatMoney(price.pays)}
        </span>
        {Number(price.mrp) > Number(price.pays) && (
          <span className={cn("text-muted-foreground line-through tabular", big ? "text-base" : "text-sm")} aria-label={`MRP ${formatMoney(price.mrp)}`}>
            {formatMoney(price.mrp)}
          </span>
        )}
        {price.discount_pct && <span className={cn("font-semibold text-[oklch(0.45_0.12_155)]", big ? "text-base" : "text-xs")}>{price.discount_pct}% off</span>}
      </div>
      <p className="text-[11px] text-muted-foreground">
        {big ? `MRP ${formatMoney(price.mrp)} · ` : ""}Incl. GST {price.gst_rate}%{unitLabel ? ` · per ${unitLabel}` : ""}
      </p>
      {price.member && (
        <p className="inline-flex items-center gap-1.5 text-sm font-medium text-[oklch(0.5_0.12_70)]" data-testid="member-price">
          <Crown className="size-3.5" /> Your {price.member.plan_name} price {formatMoney(price.member.pays)}
        </p>
      )}
      {!price.member && price.best_offer && (
        <p className="inline-flex items-center gap-1.5 text-xs text-[oklch(0.5_0.12_70)]" data-testid="member-offer">
          <Crown className="size-3.5" /> {price.best_offer.plan_name} members pay {formatMoney(price.best_offer.pays)}
        </p>
      )}
    </div>
  );
}

export function WishlistButton({ product, className, withLabel = false }) {
  const { inWishlist, toggleWishlist } = useStore();
  const on = inWishlist(product.id);
  return (
    <button type="button" onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggleWishlist(product); }}
      aria-pressed={on} aria-label={on ? `Remove ${product.name} from wishlist` : `Save ${product.name} to wishlist`}
      className={cn("inline-flex items-center gap-2 rounded-full transition-colors", withLabel ? "border px-4 py-2 text-sm font-medium hover:bg-muted" : "grid size-9 place-items-center bg-background/90 shadow-sm hover:bg-background", className)}>
      <Heart className={cn("size-4.5", on ? "fill-[oklch(0.6_0.2_25)] text-[oklch(0.6_0.2_25)]" : "text-foreground/70")} />
      {withLabel && (on ? "Saved" : "Save to wishlist")}
    </button>
  );
}

export function CompareToggle({ product, className }) {
  const list = compareList.useList();
  const on = list.includes(product.id);
  return (
    <label className={cn("inline-flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground select-none hover:text-foreground", className)}>
      <input type="checkbox" checked={on} className="size-3.5 accent-[var(--primary)]"
        onChange={() => {
          if (on) compareList.remove(product.id);
          else if (list.length >= 4) toast.info("You can compare up to 4 products. Remove one first.");
          else compareList.set([...list, product.id]);
        }} />
      <GitCompare className="size-3.5" /><span className="sr-only sm:not-sr-only">Compare</span>
    </label>
  );
}

export function ProductImage({ image, alt, className, sizes = "thumb" }) {
  if (!image) {
    return <div className={cn("grid place-items-center bg-muted text-muted-foreground", className)}><ImageOff className="size-8 opacity-50" aria-label="No image" /></div>;
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={mediaUrl(sizes === "thumb" ? image.thumb_url : image.url)} alt={alt ?? image.alt} loading="lazy" className={cn("object-contain", className)} />;
}

export function ProductCard({ product }) {
  const out = product.availability.status === "out_of_stock";
  return (
    <article aria-label={product.name} className="group relative flex flex-col overflow-hidden rounded-2xl border bg-card shadow-xs transition-shadow hover:shadow-md">
      <Link href={`/product/${product.slug}`} className="relative block aspect-square bg-white p-4">
        <ProductImage image={product.image} alt={product.name} className={cn("size-full transition-transform group-hover:scale-[1.03]", out && "opacity-50")} />
        {product.price.discount_pct && Number(product.price.discount_pct) >= 5 && (
          <span className="absolute top-3 left-3 rounded-full bg-[oklch(0.45_0.12_155)] px-2 py-0.5 text-[11px] font-semibold text-white">{product.price.discount_pct}% off</span>
        )}
      </Link>
      <WishlistButton product={product} className="absolute top-3 right-3 z-10" />
      <div className="flex flex-1 flex-col gap-2 p-4 pt-3">
        <div className="min-h-0">
          {product.brand && <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{product.brand.name}</p>}
          <h3 className="line-clamp-2 text-sm leading-snug font-medium">
            <Link href={`/product/${product.slug}`} className="after:absolute after:inset-0 after:content-[''] focus-visible:outline-none">{product.name}</Link>
          </h3>
          {product.variant_name && <p className="text-xs text-muted-foreground">{product.variant_name}{product.variants_count > 1 ? ` · ${product.variants_count} options` : ""}</p>}
        </div>
        {product.rating && <Stars value={product.rating.average} count={product.rating.count} />}
        <div className="mt-auto grid gap-2">
          <PriceBlock price={product.price} from={product.price_varies} />
          <div className="relative z-10 flex items-center justify-between gap-2">
            <StockBadge availability={product.availability} />
            <CompareToggle product={product} />
          </div>
          <CardAddButton product={product} />
        </div>
      </div>
    </article>
  );
}

export function ProductGrid({ products, className }) {
  return (
    <div className={cn("grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-4", className)}>
      {products.map((p) => <ProductCard key={p.id} product={p} />)}
    </div>
  );
}

export function ProductGridSkeleton({ count = 8 }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-4" aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="overflow-hidden rounded-2xl border bg-card">
          <Skeleton className="aspect-square rounded-none" />
          <div className="grid gap-2 p-4"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-1/2" /><Skeleton className="h-6 w-1/3" /></div>
        </div>
      ))}
    </div>
  );
}

export function ProductRail({ title, products, href, testId }) {
  if (!products?.length) return null;
  return (
    <section aria-labelledby={`${testId}-h`} data-testid={testId} className="grid gap-4">
      <div className="flex items-end justify-between gap-4">
        <h2 id={`${testId}-h`} className="text-xl font-semibold tracking-tight">{title}</h2>
        {href && <Link href={href} className="text-sm font-medium text-primary hover:underline">See all</Link>}
      </div>
      <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 sm:gap-4 [&>*]:w-44 [&>*]:shrink-0 [&>*]:snap-start sm:[&>*]:w-56">
        {products.map((p) => <ProductCard key={p.id} product={p} />)}
      </div>
    </section>
  );
}

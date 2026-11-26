"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Crown, Loader2, Star } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { CompareToggle, PriceBlock, ProductImage, ProductRail, Stars, StockBadge, WishlistButton } from "@/components/store/ProductCard";
import { ProductBuyBox } from "@/components/store/AddToCart";
import { DeliveryCheck } from "@/components/store/DeliveryCheck";
import { RecentlyViewedRail, useTrackView } from "@/components/store/RecentlyViewed";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { ROLES, useAuth } from "@/context/AuthContext";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useViewer } from "@/hooks/useViewer";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { storeService } from "@/services/store.service";

function Gallery({ images, variantId, name }) {
  const ordered = [...images.filter((i) => i.variant_id === variantId), ...images.filter((i) => i.variant_id !== variantId)];
  const [sel, setSel] = useState(0);
  const main = ordered[Math.min(sel, ordered.length - 1)];
  return (
    <div className="grid gap-3">
      <div className="aspect-square overflow-hidden rounded-3xl border bg-white p-6">
        <ProductImage image={main} alt={main?.alt ?? name} sizes="full" className="size-full" />
      </div>
      {ordered.length > 1 && (
        <div className="flex gap-2 overflow-x-auto" role="list" aria-label="Product images">
          {ordered.map((img, i) => (
            <button key={img.id} type="button" role="listitem" onClick={() => setSel(i)} aria-label={`Show image ${i + 1}`} aria-current={i === sel}
              className={cn("size-16 shrink-0 overflow-hidden rounded-xl border-2 bg-white p-1", i === sel ? "border-primary" : "border-transparent hover:border-border")}>
              <ProductImage image={img} alt="" className="size-full" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function StarInput({ value, onChange }) {
  return (
    <div role="radiogroup" aria-label="Your rating" className="flex gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => onChange(n)}
          className="rounded p-0.5 focus-visible:ring-2 focus-visible:ring-ring">
          <Star className={cn("size-7", n <= value ? "fill-[oklch(0.78_0.15_75)] text-[oklch(0.78_0.15_75)]" : "text-muted-foreground/40")} />
        </button>
      ))}
    </div>
  );
}

function ReviewForm({ slug, mine, onSaved }) {
  const [rating, setRating] = useState(mine?.rating ?? 0);
  const [title, setTitle] = useState(mine?.title ?? "");
  const [body, setBody] = useState(mine?.body ?? "");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!rating) return toast.error("Choose a star rating");
    setBusy(true);
    try {
      const r = await storeService.saveReview(slug, { rating, title, body });
      toast.success(r.status === "approved" ? "Thanks! Your review is live." : "Thanks! Your review will appear once it's checked.");
      onSaved();
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
    return undefined;
  };
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-2xl border bg-card p-5" aria-label="Write a review">
      <p className="font-medium">{mine ? "Edit your review" : "Write a review"}</p>
      <StarInput value={rating} onChange={setRating} />
      <div className="grid gap-1.5"><Label htmlFor="rv_title">Headline</Label><Input id="rv_title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
      <div className="grid gap-1.5"><Label htmlFor="rv_body">Your review</Label><Textarea id="rv_body" rows={4} maxLength={2000} value={body} onChange={(e) => setBody(e.target.value)} /></div>
      <Button type="submit" className="justify-self-start" disabled={busy}>{busy && <Loader2 className="animate-spin" />} {mine ? "Update review" : "Submit review"}</Button>
    </form>
  );
}

function Reviews({ slug, rating }) {
  const { user } = useAuth();
  const [limit, setLimit] = useState(5);
  const [nonce, setNonce] = useState(0);
  const [deleting, setDeleting] = useState(false);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fetcher = useCallback(() => storeService.reviews(slug, { page: 1, page_size: limit }), [slug, limit, nonce, user?.id]);
  const { data } = useApiQuery(fetcher);
  const isCustomer = user?.role === ROLES.CUSTOMER;
  const mine = data?.mine;
  const max = Math.max(1, ...Object.values(rating.distribution));
  return (
    <section aria-labelledby="reviews-h" className="grid gap-6" id="reviews">
      <h2 id="reviews-h" className="text-xl font-semibold tracking-tight">Ratings &amp; reviews</h2>
      <div className="grid gap-8 lg:grid-cols-[18rem_1fr]">
        <div className="grid content-start gap-4">
          <div className="flex items-end gap-3">
            <span className="text-5xl font-semibold tracking-tight tabular" data-testid="rating-average">{rating.count ? rating.average : "–"}</span>
            <div className="pb-1"><Stars value={rating.average} /><p className="text-sm text-muted-foreground">{rating.count} review{rating.count === 1 ? "" : "s"}</p></div>
          </div>
          <ul className="grid gap-1.5" aria-label="Rating breakdown">
            {Object.entries(rating.distribution).map(([star, n]) => (
              <li key={star} className="flex items-center gap-2 text-sm">
                <span className="w-6 tabular">{star}★</span>
                <span className="h-2 flex-1 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-[oklch(0.78_0.15_75)]" style={{ width: `${(n / max) * 100}%` }} /></span>
                <span className="w-6 text-right text-muted-foreground tabular">{n}</span>
              </li>
            ))}
          </ul>
          {data?.can_review && !user && <p className="text-sm"><Link href="/login" className="font-medium text-primary hover:underline">Sign in</Link> to write a review.</p>}
        </div>
        <div className="grid content-start gap-4">
          {isCustomer && data?.can_review && (
            <>
              {mine && mine.status !== "approved" && (
                <p className={cn("rounded-lg px-4 py-3 text-sm", mine.status === "rejected" ? "bg-destructive/10" : "bg-accent/60")} data-testid="my-review-status">
                  {mine.status === "pending" ? "Your review is waiting to be checked. It will appear here once approved."
                    : `Your review wasn't published: ${mine.reject_reason}. You can edit it and send it again.`}
                </p>
              )}
              <ReviewForm key={mine?.updated_at ?? "new"} slug={slug} mine={mine} onSaved={() => setNonce((n) => n + 1)} />
              {mine && <button type="button" className="justify-self-start text-sm text-destructive hover:underline" onClick={() => setDeleting(true)}>Delete my review</button>}
            </>
          )}
          {data && data.items.length === 0 && <p className="text-muted-foreground">No reviews yet{isCustomer ? " — be the first." : "."}</p>}
          <ul className="grid divide-y rounded-2xl border bg-card" aria-label="Reviews">
            {data?.items.map((r) => (
              <li key={r.id} className="grid gap-1.5 p-5">
                <div className="flex flex-wrap items-center gap-2"><Stars value={r.rating} />{r.title && <span className="font-medium">{r.title}</span>}</div>
                {r.body && <p className="text-sm leading-relaxed whitespace-pre-line">{r.body}</p>}
                <p className="text-xs text-muted-foreground">{r.author} · {formatDate(r.created_at)}{r.verified_purchase && " · Verified purchase"}</p>
              </li>
            ))}
          </ul>
          {data && data.total > data.items.length && <Button variant="outline" className="justify-self-start" onClick={() => setLimit((l) => l + 10)}>Show more reviews</Button>}
        </div>
      </div>
      <ConfirmDialog open={deleting} onOpenChange={setDeleting} destructive title="Delete your review?" confirmLabel="Delete"
        onConfirm={async () => {
          try { await storeService.deleteReview(slug); toast.success("Review deleted"); setNonce((n) => n + 1); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </section>
  );
}

function Detail({ p }) {
  useTrackView(p);
  const [variantId, setVariantId] = useState(p.default_variant_id);
  const v = p.variants.find((x) => x.id === variantId) ?? p.variants[0];
  const price = v.price;
  return (
    <div className="mx-auto grid max-w-7xl gap-14 px-4 py-6 md:px-6 md:py-8">
      <div>
        <nav aria-label="Breadcrumb" className="mb-5 text-sm text-muted-foreground">
          <Link href="/" className="hover:text-foreground">Home</Link>
          {p.breadcrumbs.map((c) => <span key={c.slug}> / <Link href={`/category/${c.slug}`} className="hover:text-foreground">{c.name}</Link></span>)}
        </nav>
        <div className="grid gap-8 lg:grid-cols-2 lg:gap-12">
          <Gallery key={variantId} images={p.images} variantId={variantId} name={p.name} />
          <div className="grid content-start gap-5">
            <div>
              {p.brand && <Link href={`/search?q=${encodeURIComponent(p.brand.name)}`} className="text-sm font-medium tracking-wide text-primary uppercase hover:underline">{p.brand.name}</Link>}
              <h1 className="mt-1 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">{p.name}</h1>
              {p.rating.count > 0 && <a href="#reviews" className="mt-2 inline-flex items-center gap-2 text-sm hover:underline"><Stars value={p.rating.average} /> {p.rating.average} · {p.rating.count} review{p.rating.count === 1 ? "" : "s"}</a>}
            </div>

            <PriceBlock price={price} size="lg" unitLabel={v.name ? undefined : p.unit} />

            {p.variants.length > 1 && (
              <fieldset className="grid gap-2">
                <legend className="mb-2 text-sm font-medium">Choose an option</legend>
                <div className="flex flex-wrap gap-2">
                  {p.variants.map((x) => (
                    <button key={x.id} type="button" onClick={() => setVariantId(x.id)} aria-pressed={x.id === v.id}
                      className={cn("grid min-w-24 gap-0.5 rounded-xl border-2 px-4 py-2 text-left text-sm transition-colors",
                        x.id === v.id ? "border-primary bg-primary/5" : "hover:border-foreground/30",
                        x.availability.status === "out_of_stock" && "text-muted-foreground")}>
                      <span className="font-medium">{x.name || x.sku}</span>
                      <span className="text-xs tabular">{formatMoney(x.price.pays)}{x.availability.status === "out_of_stock" ? " · Out of stock" : ""}</span>
                    </button>
                  ))}
                </div>
              </fieldset>
            )}

            <div className="flex flex-wrap items-center gap-4">
              <StockBadge availability={v.availability} className="text-sm" />
              <span className="text-xs text-muted-foreground font-mono">SKU {v.sku}</span>
            </div>

            <ProductBuyBox key={v.id} variant={v} name={p.name} />
            <div className="flex flex-wrap items-center gap-4">
              <WishlistButton product={p} withLabel />
              <CompareToggle product={p} className="text-sm" />
            </div>

            {price.offers?.length > 0 && (
              <div className="rounded-2xl border border-accent-foreground/15 bg-accent/40 p-4" data-testid="member-offers">
                <p className="flex items-center gap-2 text-sm font-semibold text-accent-foreground"><Crown className="size-4" /> Member prices</p>
                <ul className="mt-2 grid gap-1.5 text-sm">
                  {price.offers.map((o) => (
                    <li key={o.plan_id} className={cn("flex items-center justify-between gap-4", p.membership?.plan_name === o.plan_name && "font-semibold")}>
                      <span className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: o.badge_color || "var(--primary)" }} />{o.plan_name}{p.membership?.plan_name === o.plan_name && " (your plan)"}</span>
                      <span className="tabular">{formatMoney(o.pays)} <span className="text-xs font-normal text-muted-foreground">save {formatMoney(o.saving)}</span></span>
                    </li>
                  ))}
                </ul>
                {!p.membership && <Link href="/membership" className="mt-3 inline-block text-sm font-medium text-primary hover:underline">Become a member</Link>}
              </div>
            )}

            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 rounded-2xl border bg-card p-4 text-sm" aria-label="Tax details">
              <dt className="text-muted-foreground">Price before GST</dt><dd className="text-right tabular">{formatMoney(price.taxable_value)}</dd>
              <dt className="text-muted-foreground">GST ({price.gst_rate}%)</dt><dd className="text-right tabular">{formatMoney(price.gst_amount)}</dd>
              <dt className="font-medium">You pay</dt><dd className="text-right font-medium tabular">{formatMoney(price.pays)}</dd>
              <dd className="col-span-2 text-xs text-muted-foreground">{price.price_includes_gst ? "Sale value includes GST." : "GST is added to the sale value."} HSN {p.hsn_code}. Split into CGST + SGST or IGST at checkout depending on the delivery state.</dd>
            </dl>
            <DeliveryCheck />
          </div>
        </div>
      </div>

      {(p.description || Object.keys(p.specs).length > 0) && (
        <section aria-labelledby="about-h" className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
          <div>
            <h2 id="about-h" className="text-xl font-semibold tracking-tight">About this product</h2>
            {p.description ? <p className="mt-3 leading-relaxed whitespace-pre-line text-muted-foreground">{p.description}</p> : <p className="mt-3 text-muted-foreground">No description yet.</p>}
          </div>
          <dl className="grid content-start gap-2 rounded-2xl border bg-card p-5 text-sm" aria-label="Specifications">
            {Object.entries({ ...p.specs, ...Object.fromEntries(Object.entries(v.attributes).map(([k, x]) => [k[0].toUpperCase() + k.slice(1), x])) }).map(([k, x]) => (
              <div key={k} className="grid grid-cols-2 gap-4"><dt className="text-muted-foreground">{k}</dt><dd>{String(x)}</dd></div>
            ))}
          </dl>
        </section>
      )}

      <Reviews slug={p.slug} rating={p.rating} />
      <ProductRail title="You may also like" products={p.related} testId="related" />
      <RecentlyViewedRail excludeId={p.id} />
    </div>
  );
}

export default function ProductPage() {
  const { slug } = useParams();
  const viewer = useViewer();
  const fetcher = useCallback(() => storeService.product(slug), [slug, viewer]);
  const { data, error } = useApiQuery(fetcher, { enabled: viewer !== null });
  if (error) {
    return <div className="mx-auto max-w-3xl px-6 py-16"><EmptyState title="Product not found" description="It may have been removed or is not available right now."
      action={<Button asChild><Link href="/shop">Browse products</Link></Button>} /></div>;
  }
  if (!data || data.slug !== slug) {
    return <div className="mx-auto grid max-w-7xl gap-8 px-6 py-8 lg:grid-cols-2"><Skeleton className="aspect-square rounded-3xl" /><div className="grid content-start gap-4"><Skeleton className="h-8 w-3/4" /><Skeleton className="h-12 w-1/2" /><Skeleton className="h-32" /></div></div>;
  }
  return <Detail key={data.id} p={data} />;
}

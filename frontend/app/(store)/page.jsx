"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, BadgePercent, ChevronLeft, ChevronRight, Crown, Leaf, ReceiptText, ShieldCheck, ShoppingBasket } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ProductGridSkeleton, ProductRail } from "@/components/store/ProductCard";
import { RecentlyViewedRail } from "@/components/store/RecentlyViewed";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useViewer } from "@/hooks/useViewer";
import { formatDate, formatMoney, mediaUrl } from "@/lib/format";
import { cn } from "@/lib/utils";
import { storeService } from "@/services/store.service";

function BannerLink({ href, className, children, label }) {
  if (!href) return <div className={className}>{children}</div>;
  if (href.startsWith("/")) return <Link href={href} className={className} aria-label={label}>{children}</Link>;
  return <a href={href} className={className} aria-label={label} rel="noopener noreferrer">{children}</a>;
}

function Hero({ hero, banners }) {
  const [i, setI] = useState(0);
  const n = banners.length;
  useEffect(() => {
    if (n < 2) return undefined;
    const t = setInterval(() => setI((x) => (x + 1) % n), 6000);
    return () => clearInterval(t);
  }, [n]);

  if (!n) {
    return (
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-primary to-[oklch(0.36_0.08_165)] px-6 py-14 text-primary-foreground sm:px-12 sm:py-20">
        <div className="relative z-10 max-w-xl">
          <span className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-medium"><BadgePercent className="size-3.5" /> Member prices on everything</span>
          <h1 className="mt-5 text-4xl leading-[1.08] font-semibold tracking-tight text-balance sm:text-5xl">{hero.title}</h1>
          {hero.subtitle && <p className="mt-4 text-lg text-primary-foreground/85">{hero.subtitle}</p>}
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg" variant="secondary"><Link href="/shop">Start shopping <ArrowRight /></Link></Button>
            <Button asChild size="lg" variant="ghost" className="text-primary-foreground hover:bg-white/10 hover:text-primary-foreground">
              <Link href="/membership">See membership</Link>
            </Button>
          </div>
        </div>
        <ShoppingBasket className="pointer-events-none absolute -right-10 -bottom-10 size-80 text-white/10" aria-hidden />
      </section>
    );
  }
  const b = banners[i];
  const dark = b.theme === "dark";
  return (
    <section aria-roledescription="carousel" aria-label="Offers" className="relative overflow-hidden rounded-3xl bg-secondary">
      <h1 className="sr-only">{hero.title}</h1>
      <BannerLink href={b.link_url} label={b.title} className="relative block min-h-72 sm:min-h-96">
        {b.image_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(b.image_url)} alt="" className="absolute inset-0 size-full object-cover" />
        )}
        <div className={cn("absolute inset-0", dark ? "bg-gradient-to-r from-black/65 via-black/35 to-transparent" : "bg-gradient-to-r from-white/85 via-white/55 to-transparent")} />
        <div className={cn("relative z-10 flex min-h-72 max-w-2xl flex-col justify-center py-12 sm:min-h-96", n > 1 ? "px-14 sm:px-20" : "px-6 sm:px-12", dark ? "text-white" : "text-foreground")}>
          <h2 className="text-3xl leading-tight font-semibold tracking-tight text-balance sm:text-5xl">{b.title}</h2>
          {b.subtitle && <p className={cn("mt-3 text-lg", dark ? "text-white/85" : "text-muted-foreground")}>{b.subtitle}</p>}
          {b.cta_label && <span className={cn("mt-6 inline-flex w-fit items-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium", dark ? "bg-white text-black" : "bg-primary text-primary-foreground")}>{b.cta_label}<ArrowRight className="size-4" /></span>}
        </div>
      </BannerLink>
      {n > 1 && (
        <>
          <button type="button" aria-label="Previous offer" onClick={() => setI((i - 1 + n) % n)} className="absolute top-1/2 left-3 z-20 grid size-9 -translate-y-1/2 place-items-center rounded-full bg-background/80 shadow hover:bg-background"><ChevronLeft className="size-5" /></button>
          <button type="button" aria-label="Next offer" onClick={() => setI((i + 1) % n)} className="absolute top-1/2 right-3 z-20 grid size-9 -translate-y-1/2 place-items-center rounded-full bg-background/80 shadow hover:bg-background"><ChevronRight className="size-5" /></button>
          <div className="absolute bottom-4 left-1/2 z-20 flex -translate-x-1/2 gap-1.5">
            {banners.map((x, k) => (
              <button key={x.id} type="button" aria-label={`Offer ${k + 1} of ${n}`} aria-current={k === i} onClick={() => setI(k)}
                className={cn("h-2 rounded-full transition-all", k === i ? "w-6 bg-primary" : "w-2 bg-foreground/30")} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}

function CategoryTiles({ categories }) {
  if (!categories.length) return null;
  return (
    <section aria-labelledby="cat-h" className="grid gap-4">
      <h2 id="cat-h" className="text-xl font-semibold tracking-tight">Shop by category</h2>
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 lg:grid-cols-6">
        {categories.map((c) => (
          <Link key={c.slug} href={`/category/${c.slug}`} className="group grid justify-items-center gap-2 rounded-2xl border bg-card p-4 text-center shadow-xs transition-shadow hover:shadow-md">
            <span className="grid size-16 place-items-center overflow-hidden rounded-full bg-secondary">
              {c.image_url
                // eslint-disable-next-line @next/next/no-img-element
                ? <img src={mediaUrl(c.image_url)} alt="" className="size-full object-cover transition-transform group-hover:scale-105" />
                : <Leaf className="size-7 text-primary" aria-hidden />}
            </span>
            <span className="text-sm leading-tight font-medium [overflow-wrap:anywhere]">{c.name}</span>
            <span className="text-xs text-muted-foreground">{c.count} item{c.count === 1 ? "" : "s"}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

function MembershipSection({ membership }) {
  if (!membership) return null;
  const { plans, current } = membership;
  return (
    <section aria-labelledby="mem-h" data-testid="membership-section"
      className="grid gap-6 rounded-3xl bg-gradient-to-br from-accent to-[oklch(0.96_0.03_85)] p-6 sm:p-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] lg:items-center">
      <div>
        <span className="inline-flex items-center gap-2 text-sm font-semibold text-accent-foreground"><Crown className="size-4" /> Membership</span>
        {current ? (
          <>
            <h2 id="mem-h" className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">You&apos;re a {current.plan_name} member</h2>
            <p className="mt-2 text-muted-foreground">Member prices are already applied to everything you see. Valid until {formatDate(current.ends_at)}.</p>
            <Button asChild variant="outline" className="mt-5"><Link href="/account/membership">My membership</Link></Button>
          </>
        ) : (
          <>
            <h2 id="mem-h" className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">Members pay less on every order</h2>
            <p className="mt-2 text-muted-foreground">One fee, lower prices all year. Look for the member price on every product.</p>
            <Button asChild className="mt-5"><Link href="/membership">Compare plans <ArrowRight /></Link></Button>
          </>
        )}
      </div>
      {!current && plans.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-3">
          {plans.slice(0, 3).map((p) => (
            <Link key={p.id} href="/membership" className={cn("grid gap-1 rounded-2xl border bg-card p-4 shadow-xs hover:shadow-md", p.is_recommended && "ring-2 ring-primary")}>
              <span className="flex items-center gap-2 font-semibold"><span className="size-2.5 rounded-full" style={{ background: p.badge_color || "var(--primary)" }} />{p.name}</span>
              <span className="text-2xl font-semibold tracking-tight tabular">{Number(p.fee) === 0 ? "Free" : formatMoney(p.fee)}</span>
              <span className="text-sm text-muted-foreground">{p.discount_type === "percentage" ? `${Number(p.discount_value)}% off` : `${formatMoney(p.discount_value)} off per item`}</span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

export default function HomePage() {
  const viewer = useViewer();
  const fetcher = useCallback(() => storeService.home(), [viewer]);
  const { data, error } = useApiQuery(fetcher, { enabled: viewer !== null });
  if (error) return <div className="mx-auto max-w-7xl px-6 py-16"><EmptyState title="The shop is taking a moment" description={error} /></div>;
  return (
    <div className="mx-auto grid max-w-7xl gap-12 px-4 py-6 md:px-6 md:py-8">
      {!data ? <Skeleton className="h-80 rounded-3xl" /> : <Hero hero={data.hero} banners={data.banners.hero} />}
      {data?.banners.strip.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.banners.strip.map((b) => (
            <BannerLink key={b.id} href={b.link_url} label={b.title}
              className="relative flex min-h-28 items-center overflow-hidden rounded-2xl border bg-secondary p-5 shadow-xs hover:shadow-md">
              {b.image_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={mediaUrl(b.image_url)} alt="" className="absolute inset-0 size-full object-cover opacity-90" />
              )}
              <span className={cn("relative z-10", b.theme === "dark" && "text-white")}>
                <span className="block font-semibold">{b.title}</span>
                {b.subtitle && <span className="text-sm opacity-80">{b.subtitle}</span>}
              </span>
            </BannerLink>
          ))}
        </div>
      )}
      <ul className="grid gap-3 sm:grid-cols-3" aria-label="Why shop with us">
        {[[Leaf, "Fresh every day", "Stocked daily from local suppliers"], [ShieldCheck, "Never above MRP", "Prices include GST, always under MRP"],
          [ReceiptText, "GST invoice", "A proper tax invoice with every order"]].map(([Icon, t, d]) => (
          <li key={t} className="flex items-center gap-3 rounded-2xl border bg-card px-4 py-3">
            <Icon className="size-5 shrink-0 text-primary" /><span><span className="block text-sm font-medium">{t}</span><span className="text-xs text-muted-foreground">{d}</span></span>
          </li>
        ))}
      </ul>
      {!data ? <ProductGridSkeleton count={4} /> : (
        <>
          <CategoryTiles categories={data.categories} />
          <ProductRail title="Featured" products={data.featured} href="/shop" testId="featured" />
          <MembershipSection membership={data.membership} />
          <ProductRail title="New arrivals" products={data.new_arrivals} href="/shop?sort=newest" testId="new-arrivals" />
          <RecentlyViewedRail />
          {!data.featured.length && <EmptyState icon={ShoppingBasket} title="The shelves are being stocked" description="Products will appear here soon." />}
        </>
      )}
    </div>
  );
}

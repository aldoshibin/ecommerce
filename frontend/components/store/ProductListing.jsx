"use client";

import { useCallback, useId, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, SearchX, SlidersHorizontal, Star, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useViewer } from "@/hooks/useViewer";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { SORT_OPTIONS, storeService } from "@/services/store.service";
import { ProductGrid, ProductGridSkeleton } from "./ProductCard";

const KEYS = ["brand", "min_price", "max_price", "in_stock", "rating", "sort", "page"];

function useFilters() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const get = (k) => params.get(k) ?? "";
  const set = useCallback((changes, { resetPage = true } = {}) => {
    const next = new URLSearchParams(params.toString());
    Object.entries(changes).forEach(([k, v]) => (v === "" || v == null || v === false ? next.delete(k) : next.set(k, String(v))));
    if (resetPage && !("page" in changes)) next.delete("page");
    const qs = next.toString();
    router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: "page" in changes });
  }, [params, pathname, router]);
  return { get, set, params };
}

function FilterGroup({ title, children }) {
  return (
    <fieldset className="grid gap-2 border-b pb-5">
      <legend className="mb-2 text-sm font-semibold">{title}</legend>
      {children}
    </fieldset>
  );
}

/**
 * Checkboxes react to the click at once (uncontrolled); the panel is remounted with the URL's values
 * whenever the results change, so it never drifts from what is applied.
 */
function Filters({ data, f, category }) {
  const brands = f.get("brand").split(",").filter(Boolean);
  const uid = useId(); // the panel is rendered twice (sidebar + mobile dialog): ids must stay unique
  const [min, setMin] = useState(f.get("min_price"));
  const [max, setMax] = useState(f.get("max_price"));
  const fx = data.facets;
  const toggleBrand = (slug) => {
    const next = brands.includes(slug) ? brands.filter((b) => b !== slug) : [...brands, slug];
    f.set({ brand: next.join(",") });
  };
  const parent = fx.categories_parent;
  return (
    <div className="grid gap-5" aria-label="Filters">
      {(fx.categories.length > 0 || parent) && (
        <FilterGroup title="Category">
          {parent && (
            <Link href={`/category/${parent.slug}`} className={cn("text-sm hover:text-primary", category?.slug === parent.slug && "font-semibold text-primary")}>
              All {parent.name}
            </Link>
          )}
          {fx.categories.map((c) => (
            <Link key={c.slug} href={`/category/${c.slug}`}
              className={cn("flex justify-between text-sm hover:text-primary", parent && "pl-3", category?.slug === c.slug && "font-semibold text-primary")}>
              {c.name}<span className="text-xs text-muted-foreground tabular">{c.count}</span>
            </Link>
          ))}
        </FilterGroup>
      )}
      {fx.brands.length > 0 && (
        <FilterGroup title="Brand">
          <div className="grid max-h-60 gap-2 overflow-y-auto">
            {fx.brands.map((b) => (
              <label key={b.slug} className="flex items-center justify-between gap-2 text-sm">
                <span className="flex items-center gap-2">
                  <input type="checkbox" className="size-4 accent-[var(--primary)]" defaultChecked={brands.includes(b.slug)} onChange={() => toggleBrand(b.slug)} />
                  {b.name}
                </span>
                <span className="text-xs text-muted-foreground tabular">{b.count}</span>
              </label>
            ))}
          </div>
        </FilterGroup>
      )}
      <FilterGroup title="Price (incl. GST)">
        <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); f.set({ min_price: min, max_price: max }); }} aria-label="Price range">
          <div className="grid gap-1">
            <Label htmlFor={`${uid}-min`} className="text-xs text-muted-foreground">Min ₹</Label>
            <Input id={`${uid}-min`} inputMode="numeric" value={min} placeholder={fx.price.min ? String(Math.floor(fx.price.min)) : ""}
              onChange={(e) => setMin(e.target.value.replace(/[^\d.]/g, ""))} className="h-9" />
          </div>
          <div className="grid gap-1">
            <Label htmlFor={`${uid}-max`} className="text-xs text-muted-foreground">Max ₹</Label>
            <Input id={`${uid}-max`} inputMode="numeric" value={max} placeholder={fx.price.max ? String(Math.ceil(fx.price.max)) : ""}
              onChange={(e) => setMax(e.target.value.replace(/[^\d.]/g, ""))} className="h-9" />
          </div>
          <Button type="submit" variant="outline" size="sm" className="h-9">Go</Button>
        </form>
      </FilterGroup>
      <FilterGroup title="Availability">
        <label className="flex items-center justify-between gap-2 text-sm">
          <span className="flex items-center gap-2">
            <input type="checkbox" className="size-4 accent-[var(--primary)]" defaultChecked={f.get("in_stock") === "true"}
              onChange={(e) => f.set({ in_stock: e.target.checked ? "true" : "" })} />
            In stock only
          </span>
          <span className="text-xs text-muted-foreground tabular">{fx.in_stock}</span>
        </label>
      </FilterGroup>
      <FilterGroup title="Customer rating">
        {[4, 3].map((r) => (
          <label key={r} className="flex items-center gap-2 text-sm">
            <input type="radio" name={`${uid}-rating`} className="size-4 accent-[var(--primary)]" defaultChecked={f.get("rating") === String(r)}
              onChange={() => f.set({ rating: String(r) })} />
            <span className="inline-flex items-center gap-1">{r}<Star className="size-3.5 fill-current text-[oklch(0.78_0.15_75)]" /> &amp; up</span>
          </label>
        ))}
        {f.get("rating") && <button type="button" className="justify-self-start text-xs text-primary hover:underline" onClick={() => f.set({ rating: "" })}>Any rating</button>}
      </FilterGroup>
    </div>
  );
}

function ActiveFilters({ f }) {
  const chips = [];
  f.get("brand").split(",").filter(Boolean).forEach((b) => chips.push({ label: b.replace(/-/g, " "), clear: () => f.set({ brand: f.get("brand").split(",").filter((x) => x && x !== b).join(",") }) }));
  if (f.get("min_price") || f.get("max_price")) chips.push({ label: `${f.get("min_price") ? formatMoney(f.get("min_price")) : "₹0"} – ${f.get("max_price") ? formatMoney(f.get("max_price")) : "any"}`, clear: () => f.set({ min_price: "", max_price: "" }) });
  if (f.get("in_stock")) chips.push({ label: "In stock", clear: () => f.set({ in_stock: "" }) });
  if (f.get("rating")) chips.push({ label: `${f.get("rating")}★ & up`, clear: () => f.set({ rating: "" }) });
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Active filters">
      {chips.map((c) => (
        <button key={c.label} type="button" onClick={c.clear} className="inline-flex items-center gap-1 rounded-full border bg-card px-3 py-1 text-xs capitalize hover:bg-muted">
          {c.label}<X className="size-3" aria-label="remove" />
        </button>
      ))}
      <button type="button" className="text-xs font-medium text-primary hover:underline"
        onClick={() => f.set(Object.fromEntries(KEYS.filter((k) => k !== "sort").map((k) => [k, ""])))}>Clear all</button>
    </div>
  );
}

/**
 * Shop, category and search pages. Filters live in the URL so results can be shared and the back
 * button works; the server applies them and returns the matching facets.
 */
export function ProductListing({ category, q, title, description }) {
  const f = useFilters();
  const [mobile, setMobile] = useState(false);
  const query = { q: q || undefined, category: category || undefined, ...Object.fromEntries(KEYS.map((k) => [k, f.get(k) || undefined])) };
  const key = JSON.stringify(query);
   
  const viewer = useViewer();
  const fetcher = useCallback(() => storeService.products(JSON.parse(key)), [key, viewer]);
  const { data, error, loading } = useApiQuery(fetcher, { enabled: viewer !== null });
  const sorts = SORT_OPTIONS.filter((s) => !s.searchOnly || q);
  const cat = data?.category;
  const heading = title ?? (q ? `Results for “${q}”` : cat?.name ?? "All products");

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 md:px-6">
      <nav aria-label="Breadcrumb" className="mb-3 text-sm text-muted-foreground">
        <Link href="/" className="hover:text-foreground">Home</Link>
        {cat?.parent && <> / <Link href={`/category/${cat.parent.slug}`} className="hover:text-foreground">{cat.parent.name}</Link></>}
        {cat ? <> / <span className="text-foreground">{cat.name}</span></> : !q && <> / <span className="text-foreground">Shop</span></>}
        {q && <> / <span className="text-foreground">Search</span></>}
      </nav>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{heading}</h1>
          {(description ?? cat?.description) && <p className="mt-1 max-w-2xl text-muted-foreground">{description ?? cat?.description}</p>}
          {data && <p className="mt-1 text-sm text-muted-foreground" data-testid="result-count">{data.total} product{data.total === 1 ? "" : "s"}</p>}
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" className="lg:hidden" onClick={() => setMobile(true)}><SlidersHorizontal /> Filters</Button>
          <Label htmlFor="sort" className="sr-only">Sort by</Label>
          <NativeSelect id="sort" value={data?.sort ?? f.get("sort")} onChange={(e) => f.set({ sort: e.target.value })} className="w-48">
            {sorts.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </NativeSelect>
        </div>
      </div>

      <div className="grid gap-8 lg:grid-cols-[15rem_1fr]">
        <aside className="hidden lg:block">{data && <Filters data={data} f={f} category={cat} key={key} />}</aside>
        <div className="grid content-start gap-5" aria-busy={loading}>
          <ActiveFilters f={f} />
          {error ? <EmptyState title="Couldn't load products" description={error} />
            : !data ? <ProductGridSkeleton />
            : data.items.length === 0 ? (
              <EmptyState icon={SearchX} title={q ? `Nothing matches “${q}”` : "No products here yet"}
                description="Try fewer words, another spelling, or clear some filters."
                action={<Button asChild variant="outline"><Link href="/shop">Browse all products</Link></Button>} />
            ) : (
              <>
                <ProductGrid products={data.items} className={cn("transition-opacity", loading && "opacity-60")} />
                {data.pages > 1 && (
                  <nav aria-label="Pages" className="flex items-center justify-center gap-2 pt-4">
                    <Button variant="outline" size="icon" aria-label="Previous page" disabled={data.page <= 1} onClick={() => f.set({ page: data.page - 1 })}><ChevronLeft /></Button>
                    <span className="text-sm tabular">Page {data.page} of {data.pages}</span>
                    <Button variant="outline" size="icon" aria-label="Next page" disabled={data.page >= data.pages} onClick={() => f.set({ page: data.page + 1 })}><ChevronRight /></Button>
                  </nav>
                )}
              </>
            )}
        </div>
      </div>

      <Dialog open={mobile} onOpenChange={setMobile}>
        <DialogContent className="max-h-[85vh] overflow-y-auto">
          <DialogTitle>Filters</DialogTitle>
          {data && <Filters data={data} f={{ ...f, set: (c) => { f.set(c); setMobile(false); } }} category={cat} key={key} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}

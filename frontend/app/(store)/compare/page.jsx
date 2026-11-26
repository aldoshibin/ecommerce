"use client";

import { useCallback } from "react";
import Link from "next/link";
import { GitCompare, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PriceBlock, ProductImage, Stars, StockBadge, WishlistButton } from "@/components/store/ProductCard";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useViewer } from "@/hooks/useViewer";
import { compareList } from "@/lib/local-list";
import { storeService } from "@/services/store.service";

function Table({ ids }) {
  const key = ids.join(",");
  const viewer = useViewer();
  const fetcher = useCallback(() => storeService.compare(key.split(",").map(Number)), [key, viewer]);
  const { data, error } = useApiQuery(fetcher, { enabled: viewer !== null });
  if (error) return <EmptyState title="Couldn't load the comparison" description={error} />;
  if (!data) return <Skeleton className="h-96" />;
  const items = data.items;
  if (!items.length) return <EmptyState icon={GitCompare} title="These products are no longer available" action={<Button onClick={() => compareList.clear()}>Clear</Button>} />;
  return (
    <div className="overflow-x-auto rounded-2xl border bg-card">
      <table className="w-full min-w-[640px] table-fixed text-sm" aria-label="Product comparison">
        <thead>
          <tr>
            <th className="w-36 p-4 text-left align-bottom text-xs font-medium tracking-wide text-muted-foreground uppercase">Product</th>
            {items.map((p) => (
              <th key={p.id} scope="col" className="relative p-4 text-left align-top font-normal">
                <button type="button" aria-label={`Remove ${p.name} from comparison`} onClick={() => compareList.remove(p.id)}
                  className="absolute top-2 right-2 grid size-7 place-items-center rounded-full hover:bg-muted"><X className="size-4" /></button>
                <Link href={`/product/${p.slug}`} className="grid gap-2">
                  <ProductImage image={p.image} alt={p.name} className="aspect-square w-full rounded-lg bg-white p-2" />
                  <span className="font-medium">{p.name}</span>
                </Link>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          <tr><th scope="row" className="p-4 text-left font-medium text-muted-foreground">Price</th>{items.map((p) => <td key={p.id} className="p-4 align-top"><PriceBlock price={p.price} from={p.price_varies} /></td>)}</tr>
          <tr><th scope="row" className="p-4 text-left font-medium text-muted-foreground">Availability</th>{items.map((p) => <td key={p.id} className="p-4"><StockBadge availability={p.availability} /></td>)}</tr>
          <tr><th scope="row" className="p-4 text-left font-medium text-muted-foreground">Rating</th>{items.map((p) => <td key={p.id} className="p-4">{p.rating ? <Stars value={p.rating.average} count={p.rating.count} /> : <span className="text-muted-foreground">No reviews yet</span>}</td>)}</tr>
          {data.spec_labels.map((label) => (
            <tr key={label}><th scope="row" className="p-4 text-left font-medium text-muted-foreground">{label}</th>{items.map((p) => <td key={p.id} className="p-4">{p.specs[label] ?? "—"}</td>)}</tr>
          ))}
          <tr><th scope="row" className="p-4" />{items.map((p) => <td key={p.id} className="p-4"><WishlistButton product={p} withLabel /></td>)}</tr>
        </tbody>
      </table>
    </div>
  );
}

export default function ComparePage() {
  const ids = compareList.useList();
  return (
    <div className="mx-auto max-w-7xl px-4 py-8 md:px-6">
      <div className="mb-6 flex items-end justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Compare products</h1>
        {ids.length > 0 && <Button variant="outline" onClick={() => compareList.clear()}>Clear all</Button>}
      </div>
      {ids.length === 0
        ? <EmptyState icon={GitCompare} title="Nothing to compare yet" description="Tick “Compare” on up to 4 products." action={<Button asChild><Link href="/shop">Browse products</Link></Button>} />
        : <Table ids={ids} />}
    </div>
  );
}

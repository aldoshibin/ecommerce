"use client";

import Link from "next/link";
import { Heart } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { shopperService } from "@/services/store.service";
import { ProductGrid, ProductGridSkeleton } from "./ProductCard";
import { useStore } from "./StoreProvider";

/** The signed-in customer's saved products. Removing a heart hides the card straight away. */
export function WishlistGrid() {
  const { data, error } = useApiQuery(shopperService.wishlist);
  const { inWishlist } = useStore();
  if (error) return <EmptyState title="Couldn't load your wishlist" description={error} />;
  if (!data) return <ProductGridSkeleton count={4} />;
  const items = data.filter((p) => inWishlist(p.id));
  if (!items.length) {
    return <EmptyState icon={Heart} title="Your wishlist is empty" description="Tap the heart on any product to save it for later."
      action={<Button asChild><Link href="/shop">Browse products</Link></Button>} />;
  }
  return <ProductGrid products={items} />;
}

"use client";

import Link from "next/link";
import { Heart } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ProductGridSkeleton } from "@/components/store/ProductCard";
import { WishlistGrid } from "@/components/store/WishlistGrid";
import { EmptyState } from "@/components/shared/EmptyState";
import { ROLES, useAuth } from "@/context/AuthContext";

export default function WishlistPage() {
  const { user, status } = useAuth();
  return (
    <div className="mx-auto max-w-7xl px-4 py-8 md:px-6">
      <h1 className="mb-6 text-2xl font-semibold tracking-tight sm:text-3xl">Wishlist</h1>
      {status === "loading" ? <ProductGridSkeleton count={4} />
        : !user ? (
          <EmptyState icon={Heart} title="Sign in to see your wishlist" description="Saved products stay with your account on every device."
            action={<Button asChild><Link href="/login">Sign in</Link></Button>} />
        ) : user.role !== ROLES.CUSTOMER ? <EmptyState title="Wishlists are for customer accounts" />
        : <WishlistGrid />}
    </div>
  );
}

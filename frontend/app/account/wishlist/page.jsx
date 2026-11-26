"use client";

import { PageHeader } from "@/components/layout/DashboardShell";
import { WishlistGrid } from "@/components/store/WishlistGrid";

export default function AccountWishlistPage() {
  return (
    <>
      <PageHeader title="Wishlist" description="Products you've saved. Prices shown are today's, including your member price." />
      <WishlistGrid />
    </>
  );
}

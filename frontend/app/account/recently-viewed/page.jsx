"use client";

import Link from "next/link";
import { History } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ProductGrid, ProductGridSkeleton } from "@/components/store/ProductCard";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { recentList } from "@/lib/local-list";
import { apiErrorMessage } from "@/lib/utils";
import { shopperService } from "@/services/store.service";

export default function RecentlyViewedPage() {
  const { data, error, reload } = useApiQuery(shopperService.recent);
  const clear = async () => {
    try {
      await shopperService.clearRecent();
      recentList.clear();
      toast.success("History cleared");
      reload();
    } catch (err) {
      toast.error(apiErrorMessage(err));
    }
  };
  return (
    <>
      <PageHeader title="Recently viewed" description="The last products you looked at, newest first."
        actions={data?.length ? <Button variant="outline" onClick={clear}>Clear history</Button> : null} />
      {error ? <EmptyState title="Couldn't load your history" description={error} />
        : !data ? <ProductGridSkeleton count={4} />
        : !data.length ? <EmptyState icon={History} title="Nothing here yet" description="Products you open will show up here."
          action={<Button asChild><Link href="/shop">Browse products</Link></Button>} />
        : <ProductGrid products={data} />}
    </>
  );
}

"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ProductEditor } from "@/components/admin/products/ProductEditor";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useApiQuery } from "@/hooks/useApiQuery";
import { apiErrorMessage } from "@/lib/utils";
import { productService } from "@/services/catalog.service";

function EditProduct() {
  const { id } = useParams();
  const router = useRouter();
  const fetcher = useCallback(() => productService.get(id), [id]);
  const { data, error } = useApiQuery(fetcher);
  const [latest, setLatest] = useState(null); // product returned by the most recent save
  // Bumped on every save so the editor and price history refresh even when two saves fall in
  // the same second (timestamps are stored to the second, so updated_at alone isn't enough).
  const [revision, setRevision] = useState(0);
  const onChanged = useCallback((p) => {
    setLatest(p);
    setRevision((r) => r + 1);
  }, []);
  const [confirm, setConfirm] = useState(false);
  const product = latest && data && latest.id === data.id ? latest : data;

  if (error) {
    return (
      <EmptyState title="Product not found" description={error}
        action={<Button asChild variant="outline"><Link href="/admin/products"><ArrowLeft /> Back to products</Link></Button>} />
    );
  }
  if (!product) return <Skeleton className="h-[600px]" />;

  return (
    <>
      <ProductEditor product={product} revision={revision} onChanged={onChanged} />
      <div className="mt-10 flex items-center justify-between rounded-xl border border-destructive/30 p-4">
        <div>
          <p className="font-medium">Delete product</p>
          <p className="text-sm text-muted-foreground">Removes it from the catalogue. Its SKUs stay reserved and its history is kept.</p>
        </div>
        <Button variant="outline" className="text-destructive" onClick={() => setConfirm(true)}><Trash2 /> Delete</Button>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} destructive title={`Delete ${product.name}?`} confirmLabel="Delete product"
        onConfirm={async () => {
          try { await productService.remove(product.id); toast.success("Product deleted"); router.replace("/admin/products"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="products.manage">
      <EditProduct />
    </RequirePermission>
  );
}

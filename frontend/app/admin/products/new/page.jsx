"use client";

import { ProductEditor } from "@/components/admin/products/ProductEditor";
import { RequirePermission } from "@/components/shared/RequirePermission";

export default function NewProductPage() {
  return (
    <RequirePermission permission="products.manage">
      <ProductEditor />
    </RequirePermission>
  );
}

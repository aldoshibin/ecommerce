"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { POEditor } from "@/components/admin/purchasing/POEditor";
import { PageLoader } from "@/components/shared/PageLoader";
import { RequirePermission } from "@/components/shared/RequirePermission";

function NewPO() {
  const supplier = useSearchParams().get("supplier");
  return <POEditor defaultSupplierId={supplier && /^\d+$/.test(supplier) ? Number(supplier) : undefined} />;
}

export default function Page() {
  return (
    <RequirePermission permission="purchases.manage">
      <Suspense fallback={<PageLoader />}><NewPO /></Suspense>
    </RequirePermission>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { CouponForm } from "@/components/admin/coupons/CouponForm";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useCouponOptions } from "../useCouponOptions";

function NewCoupon() {
  const router = useRouter();
  const { tree, plans, ready } = useCouponOptions();
  return (
    <>
      <PageHeader title="New voucher" actions={<Button asChild variant="outline"><Link href="/admin/coupons"><ArrowLeft /> All vouchers</Link></Button>} />
      {!ready ? <Skeleton className="h-[600px]" /> : <CouponForm tree={tree} plans={plans} onSaved={(c) => router.replace(`/admin/coupons/${c.id}`)} />}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="coupons.manage">
      <NewCoupon />
    </RequirePermission>
  );
}

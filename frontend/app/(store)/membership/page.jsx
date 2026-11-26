"use client";

import { PlansGrid } from "@/components/membership/PlansGrid";

/** Public plans page: works signed out; signed-in customers see their own join / renew / upgrade price. */
export default function MembershipPlansPage() {
  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-14">
      <div className="mb-10 max-w-2xl">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Membership plans</h1>
        <p className="mt-3 text-muted-foreground">
          Members pay less on every order. Prices shown include GST. Pay for your plan at the store counter and it&apos;s active straight away.
        </p>
      </div>
      <PlansGrid />
    </div>
  );
}

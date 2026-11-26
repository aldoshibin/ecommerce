"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { GitCompare, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { MembershipPopup } from "@/components/membership/MembershipPopup";
import { compareList } from "@/lib/local-list";
import { StoreFooter } from "./StoreFooter";
import { StoreHeader } from "./StoreHeader";
import { StoreProvider } from "./StoreProvider";

function CompareBar() {
  const list = compareList.useList();
  const pathname = usePathname();
  if (!list.length || pathname === "/compare") return null;
  return (
    <div className="fixed inset-x-0 bottom-4 z-30 flex justify-center px-4" role="region" aria-label="Compare products">
      <div className="flex items-center gap-3 rounded-full border bg-background/95 py-2 pr-2 pl-5 shadow-lg backdrop-blur">
        <GitCompare className="size-4 text-primary" />
        <span className="text-sm font-medium">{list.length} of 4 selected</span>
        <Button asChild size="sm" className="rounded-full"><Link href="/compare">Compare</Link></Button>
        <Button size="icon" variant="ghost" className="size-8 rounded-full" aria-label="Clear comparison" onClick={() => compareList.clear()}><X /></Button>
      </div>
    </div>
  );
}

export function StoreShell({ children }) {
  return (
    <StoreProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2">
        Skip to content
      </a>
      <StoreHeader />
      <main id="main" className="flex-1">{children}</main>
      <StoreFooter />
      <CompareBar />
      <MembershipPopup />
    </StoreProvider>
  );
}

"use client";

import { useSearchParams } from "next/navigation";
import { ProductListing } from "@/components/store/ProductListing";

export default function SearchPage() {
  const q = (useSearchParams().get("q") ?? "").trim();
  return <ProductListing key={q} q={q} title={q ? undefined : "Search"} />;
}

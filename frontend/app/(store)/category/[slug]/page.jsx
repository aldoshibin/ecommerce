"use client";

import { useParams } from "next/navigation";
import { ProductListing } from "@/components/store/ProductListing";

export default function CategoryPage() {
  const { slug } = useParams();
  return <ProductListing key={slug} category={slug} />;
}

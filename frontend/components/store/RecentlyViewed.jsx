"use client";

import { useEffect, useState } from "react";
import { ROLES, useAuth } from "@/context/AuthContext";
import { recentList } from "@/lib/local-list";
import { shopperService, storeService } from "@/services/store.service";
import { ProductRail } from "./ProductCard";

/** Signed-in customers' history is kept on the server; guests' in this browser. */
export function useTrackView(product) {
  const { user, status } = useAuth();
  const id = product?.id;
  const slug = product?.slug;
  useEffect(() => {
    if (!id || status === "loading") return;
    recentList.add(id);
    if (user?.role === ROLES.CUSTOMER) shopperService.recordView(slug).catch(() => {});
  }, [id, slug, user?.role, status]);
}

export function RecentlyViewedRail({ excludeId, title = "Recently viewed" }) {
  const { user, status } = useAuth();
  const local = recentList.useList();
  const [items, setItems] = useState([]);
  const isCustomer = user?.role === ROLES.CUSTOMER;
  const localKey = local.join(",");
  useEffect(() => {
    if (status === "loading") return undefined;
    let alive = true;
    const ids = localKey ? localKey.split(",").map(Number) : [];
    const load = isCustomer ? shopperService.recent() : ids.length ? storeService.cards(ids) : Promise.resolve([]);
    load.then((r) => alive && setItems(r)).catch(() => {});
    return () => {
      alive = false;
    };
  }, [isCustomer, status, localKey]);
  return <ProductRail title={title} products={items.filter((p) => p.id !== excludeId).slice(0, 10)} testId="recently-viewed" />;
}

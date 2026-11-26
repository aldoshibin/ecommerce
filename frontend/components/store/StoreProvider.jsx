"use client";

import { notificationService } from "@/services/notification.service";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";
import { ROLES, useAuth } from "@/context/AuthContext";
import { apiErrorMessage } from "@/lib/utils";
import { shopperService, storeService } from "@/services/store.service";
import { CartProvider } from "./CartProvider";

const StoreContext = createContext(null);

/**
 * Shared storefront state: public settings, the category tree and the shopper's wishlist ids.
 * Wishlist changes are optimistic and rolled back if the server refuses.
 */
export function StoreProvider({ children }) {
  const { user, status } = useAuth();
  const router = useRouter();
  const [settings, setSettings] = useState(null);
  const [categories, setCategories] = useState([]);
  const [wish, setWish] = useState(() => new Set());
  const [unread, setUnread] = useState(0);
  const pathname = usePathname();
  const isCustomer = user?.role === ROLES.CUSTOMER;

  useEffect(() => {
    let alive = true;
    storeService.publicSettings().then((s) => alive && setSettings(s)).catch(() => alive && setSettings({}));
    storeService.categories().then((c) => alive && setCategories(c)).catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (status === "loading") return undefined;
    let alive = true;
    const load = isCustomer ? shopperService.wishlist().then((items) => new Set(items.map((c) => c.id))) : Promise.resolve(new Set());
    load.then((s) => alive && setWish(s)).catch(() => {});
    return () => {
      alive = false;
    };
  }, [isCustomer, status, user?.id]);

  const refreshUnread = useCallback(() => {
    if (!isCustomer) return Promise.resolve();
    return notificationService.unreadCount().then((r) => setUnread(r.unread)).catch(() => {});
  }, [isCustomer]);

  useEffect(() => {
    if (!isCustomer) return undefined;
    refreshUnread();
    const t = setInterval(refreshUnread, 60000);
    return () => clearInterval(t);
  }, [isCustomer, refreshUnread, pathname]);

  const toggleWishlist = useCallback(async (product) => {
    if (!user) {
      toast.info("Sign in to save products to your wishlist");
      router.push("/login");
      return;
    }
    if (!isCustomer) {
      toast.info("Wishlists are for customer accounts");
      return;
    }
    const had = wish.has(product.id);
    setWish((s) => {
      const n = new Set(s);
      if (had) n.delete(product.id);
      else n.add(product.id);
      return n;
    });
    try {
      if (had) await shopperService.removeFromWishlist(product.id);
      else await shopperService.addToWishlist(product.slug);
      toast.success(had ? "Removed from your wishlist" : "Saved to your wishlist");
    } catch (err) {
      setWish((s) => {
        const n = new Set(s);
        if (had) n.add(product.id);
        else n.delete(product.id);
        return n;
      });
      toast.error(apiErrorMessage(err));
    }
  }, [user, isCustomer, wish, router]);

  const value = useMemo(() => ({
    settings, categories, storeName: settings?.company?.trade_name || "New Supermarket",
    inWishlist: (id) => wish.has(id), wishlistCount: wish.size, toggleWishlist, isCustomer,
    unread: isCustomer ? unread : 0, setUnread, refreshUnread,
  }), [settings, categories, wish, toggleWishlist, isCustomer, unread, refreshUnread]);

  return <StoreContext.Provider value={value}><CartProvider>{children}</CartProvider></StoreContext.Provider>;
}

export function useStore() {
  const ctx = useContext(StoreContext);
  if (!ctx) throw new Error("useStore must be used inside <StoreProvider>");
  return ctx;
}

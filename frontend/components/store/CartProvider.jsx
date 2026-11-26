"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { ROLES, useAuth } from "@/context/AuthContext";
import { apiErrorMessage } from "@/lib/utils";
import { cartService } from "@/services/order.service";

/* ------------------------------------------------------------------ guest cart (browser only)
   Signed-out visitors keep [{variant_id, quantity}] in localStorage. It is priced by the server like
   any cart and moved into the account at sign-in. */
const KEY = "store.cart";
const listeners = new Set();
let memory = [];
let cachedRaw = null;
let cached = [];
const EMPTY = [];

function readGuest() {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw !== cachedRaw) {
      cachedRaw = raw;
      const parsed = raw ? JSON.parse(raw) : [];
      cached = Array.isArray(parsed)
        ? parsed.filter((x) => Number.isInteger(x?.variant_id) && Number(x.quantity) > 0).slice(0, 100)
        : [];
    }
    return cached;
  } catch {
    return memory;
  }
}

function writeGuest(list) {
  memory = list;
  try {
    window.localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* memory only */
  }
  listeners.forEach((l) => l());
}

function subscribe(l) {
  listeners.add(l);
  const onStorage = (e) => e.key === KEY && l();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(l);
    window.removeEventListener("storage", onStorage);
  };
}

const CartContext = createContext(null);
const isCustomerOf = (user) => user?.role === ROLES.CUSTOMER;

export function CartProvider({ children }) {
  const { user, status } = useAuth();
  const router = useRouter();
  const guest = useSyncExternalStore(subscribe, readGuest, () => EMPTY);
  const [owned, setOwned] = useState({ uid: null, cart: null });
  const server = isCustomerOf(user) && owned.uid === user.id ? owned.cart : null;
  const uidNow = user?.id ?? null;
  const setServer = useCallback((cart) => setOwned({ uid: uidNow, cart }), [uidNow]);
  const [busy, setBusy] = useState(false);
  const isCustomer = isCustomerOf(user);
  const isStaff = !!user && !isCustomer;
  const merging = useRef(false);

  // Load the account cart; bring in anything added while signed out.
  useEffect(() => {
    if (status === "loading") return undefined;
    if (!isCustomer) return undefined;
    let alive = true;
    const pending = readGuest();
    let load;
    if (pending.length && !merging.current) {
      merging.current = true;
      load = cartService.merge(pending)
        .then((c) => {
          writeGuest([]);
          toast.success("We've added the items from your earlier visit to your cart");
          return c;
        })
        .finally(() => {
          merging.current = false;
        });
    } else {
      load = cartService.get();
    }
    const uid = user.id;
    load.then((c) => alive && setOwned({ uid, cart: c })).catch(() => {});
    return () => {
      alive = false;
    };
  }, [isCustomer, status, user?.id]);

  const quantityOf = useCallback((variantId) => {
    const items = isCustomer ? server?.items ?? [] : guest;
    return Number(items.find((i) => i.variant_id === variantId)?.quantity ?? 0);
  }, [isCustomer, server, guest]);

  const setQty = useCallback(async (variantId, qty, { quiet = false } = {}) => {
    if (isStaff) {
      toast.info("Carts are for customer accounts. Sign in as a customer to shop.");
      return false;
    }
    if (!isCustomer) {
      const rest = readGuest().filter((i) => i.variant_id !== variantId);
      writeGuest(qty > 0 ? [...rest, { variant_id: variantId, quantity: String(qty) }] : rest);
      return true;
    }
    setBusy(true);
    try {
      setServer(qty > 0 ? await cartService.setItem(variantId, qty) : await cartService.remove(variantId));
      return true;
    } catch (err) {
      if (!quiet) toast.error(apiErrorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  }, [isCustomer, isStaff, setServer]);

  const add = useCallback(async (variantId, qty = 1, { name, goToCart = false } = {}) => {
    const ok = await setQty(variantId, quantityOf(variantId) + qty);
    if (!ok) return false;
    if (goToCart) router.push("/cart");
    else toast.success(name ? `${name} added to your cart` : "Added to your cart", { action: { label: "View cart", onClick: () => router.push("/cart") } });
    return true;
  }, [setQty, quantityOf, router]);

  const remove = useCallback((variantId) => setQty(variantId, 0), [setQty]);

  const applyCoupon = useCallback(async (code) => {
    const c = await cartService.applyCoupon(code); // errors bubble to the form
    setServer(c);
    return c;
  }, [setServer]);

  const removeCoupon = useCallback(async () => setServer(await cartService.removeCoupon()), [setServer]);
  const refresh = useCallback(async () => {
    if (isCustomer) setServer(await cartService.get());
  }, [isCustomer, setServer]);

  const count = isCustomer ? Number(server?.count ?? 0) : guest.reduce((n, i) => n + Number(i.quantity), 0);
  const value = useMemo(() => ({
    mode: isCustomer ? "account" : isStaff ? "staff" : "guest",
    ready: status !== "loading" && (!isCustomer || server !== null),
    server, guestItems: guest, count, busy, quantityOf, add, setQty, remove, applyCoupon, removeCoupon, refresh, setServer,
  }), [isCustomer, isStaff, status, server, guest, count, busy, quantityOf, add, setQty, remove, applyCoupon, removeCoupon, refresh, setServer]);

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart() {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error("useCart must be used inside <CartProvider>");
  return ctx;
}

export function clearGuestCart() {
  writeGuest([]);
}

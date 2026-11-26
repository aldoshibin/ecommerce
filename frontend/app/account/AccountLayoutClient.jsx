"use client";

import { Bell, CreditCard, Crown, Heart, History, KeyRound, LayoutDashboard, MapPin, Package, Receipt, RotateCcw, Ticket } from "lucide-react";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { MembershipPopup } from "@/components/membership/MembershipPopup";
import { RequireAuth } from "@/components/shared/RequireAuth";
import Link from "next/link";
import { StoreProvider, useStore } from "@/components/store/StoreProvider";
import { ROLES } from "@/context/AuthContext";

const NAV = [
  {
    section: "My account",
    items: [
      { href: "/account", label: "Overview", icon: LayoutDashboard },
      { href: "/account/addresses", label: "Addresses", icon: MapPin },
      { href: "/account/security", label: "Password & security", icon: KeyRound },
    ],
  },
  {
    section: "Shopping",
    items: [
      { href: "/account/orders", label: "My orders", icon: Package },
      { href: "/account/payments", label: "Payments", icon: CreditCard },
      { href: "/account/membership", label: "Membership", icon: Crown },
      { href: "/account/coupons", label: "My coupons", icon: Ticket },
      { href: "/account/wishlist", label: "Wishlist", icon: Heart },
      { href: "/account/recently-viewed", label: "Recently viewed", icon: History },
      { href: "/account/invoices", label: "Invoices", icon: Receipt },
      { href: "/account/returns", label: "Returns", icon: RotateCcw },
      { href: "/account/notifications", label: "Notifications", icon: Bell },
    ],
  },
];

function AccountBell() {
  const { unread } = useStore();
  return (
    <Link href="/account/notifications" aria-label={unread ? `Notifications (${unread} unread)` : "Notifications"} data-testid="account-bell"
      className="relative grid size-9 place-items-center rounded-full hover:bg-muted">
      <Bell className="size-5" />
      {unread > 0 && (
        <span className="absolute -top-0.5 -right-0.5 grid min-w-5 place-items-center rounded-full bg-primary px-1 text-[11px] font-semibold text-primary-foreground tabular">{unread > 99 ? "99+" : unread}</span>
      )}
    </Link>
  );
}

export function AccountLayoutClient({ children }) {
  return (
    <RequireAuth roles={[ROLES.CUSTOMER]}>
      <StoreProvider>
        <DashboardShell nav={NAV} variant="customer" headerExtra={<AccountBell />}>
          {children}
          <MembershipPopup />
        </DashboardShell>
      </StoreProvider>
    </RequireAuth>
  );
}

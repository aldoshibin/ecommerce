"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarClock, Crown, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { ROLES, useAuth } from "@/context/AuthContext";
import { formatDate, formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { membershipService } from "@/services/membership.service";

const THEMES = {
  emerald: { band: "bg-gradient-to-br from-primary to-[oklch(0.42_0.1_165)] text-primary-foreground", button: "" },
  saffron: { band: "bg-gradient-to-br from-[oklch(0.78_0.15_70)] to-[oklch(0.65_0.18_45)] text-[oklch(0.25_0.05_50)]",
    button: "bg-[oklch(0.6_0.17_50)] text-white hover:bg-[oklch(0.55_0.17_50)]" },
  midnight: { band: "bg-gradient-to-br from-[oklch(0.3_0.06_265)] to-[oklch(0.18_0.04_265)] text-white",
    button: "bg-[oklch(0.3_0.06_265)] text-white hover:bg-[oklch(0.25_0.06_265)]" },
};
const DAY = 86_400_000;

// Browser storage can be unavailable (private mode, blocked) — the popup then simply shows each time.
function storage(kind) {
  try {
    return kind === "session" ? window.sessionStorage : window.localStorage;
  } catch {
    return null;
  }
}

function alreadySeen(key, frequency) {
  try {
    if (frequency === "once_per_session") return storage("session")?.getItem(key) === "1";
    const at = Number(storage("local")?.getItem(key) || 0);
    return Date.now() - at < (frequency === "once_per_week" ? 7 : 1) * DAY;
  } catch {
    return false;
  }
}

function markSeen(key, frequency) {
  try {
    if (frequency === "once_per_session") storage("session")?.setItem(key, "1");
    else storage("local")?.setItem(key, String(Date.now()));
  } catch {
    /* ignore */
  }
}

/** Shown to customers after sign-in, at the frequency set in Settings → Membership popup. */
export function MembershipPopup() {
  const { user } = useAuth();
  const [popup, setPopup] = useState(null);
  const [open, setOpen] = useState(false);
  const isCustomer = user?.role === ROLES.CUSTOMER;
  const userId = user?.id;

  useEffect(() => {
    if (!isCustomer) return undefined;
    let alive = true;
    membershipService.popup().then((p) => {
      if (!alive || !p.show) return;
      const key = `membership-popup:${userId}:${p.mode}`;
      if (alreadySeen(key, p.frequency)) return;
      markSeen(key, p.frequency);
      setPopup(p);
      setOpen(true);
    }).catch(() => {});
    return () => {
      alive = false;
    };
  }, [isCustomer, userId]);

  if (!popup) return null;
  const theme = THEMES[popup.theme] ?? THEMES.emerald;
  const m = popup.membership;
  const cheapest = popup.plans?.length ? popup.plans.reduce((a, b) => (Number(a.fee) <= Number(b.fee) ? a : b)) : null;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="overflow-hidden p-0 sm:max-w-md" showCloseButton={false} data-testid="membership-popup" data-mode={popup.mode}>
        <div className={cn("relative px-6 pt-8 pb-6", theme.band)}>
          <button type="button" onClick={() => setOpen(false)} aria-label="Close"
            className="absolute top-3 right-3 rounded-full p-1.5 opacity-80 hover:bg-white/15 hover:opacity-100">
            <X className="size-4" />
          </button>
          {popup.mode === "expiring" ? <CalendarClock className="size-8" /> : <Crown className="size-8" />}
          <DialogTitle className="mt-3 text-xl font-semibold">{popup.title}</DialogTitle>
          {popup.message && <DialogDescription className="mt-1.5 text-current opacity-90">{popup.message}</DialogDescription>}
          {!popup.message && m && <DialogDescription className="mt-1.5 text-current opacity-90">You&apos;re on {m.plan.name}.</DialogDescription>}
        </div>
        <div className="grid gap-4 px-6 pb-6">
          {popup.mode === "promo" && (
            <ul className="grid gap-2 text-sm">
              {popup.plans.slice(0, 3).map((p) => (
                <li key={p.id} className="flex items-center justify-between rounded-lg border px-3 py-2">
                  <span className="font-medium">{p.name}</span>
                  <span className="tabular text-muted-foreground">{Number(p.fee) === 0 ? "Free" : formatMoney(p.fee)}</span>
                </li>
              ))}
              {popup.pending && (
                <li className="rounded-lg bg-warning/15 px-3 py-2 text-xs">
                  Your request {popup.pending.number} is waiting for payment of {formatMoney(popup.pending.amount_due)} at the counter.
                </li>
              )}
              {!popup.pending && cheapest && popup.plans.length > 1 && <li className="text-xs text-muted-foreground">Plans from {formatMoney(cheapest.fee)}.</li>}
            </ul>
          )}
          {popup.mode !== "promo" && m && (
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">Plan</dt><dd className="font-medium">{m.plan.name}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Valid until</dt><dd className="font-medium">{formatDate(m.ends_at)}</dd></div>
              {popup.scheduled && <div className="col-span-2 text-xs text-muted-foreground">Renewal booked from {formatDate(popup.scheduled.starts_at)}.</div>}
            </dl>
          )}
          <div className="flex gap-2">
            <Button asChild className={cn("flex-1", theme.button)} onClick={() => setOpen(false)}>
              <Link href="/account/membership">
                {popup.mode === "promo" ? popup.cta_label : popup.mode === "expiring" ? "Renew membership" : "View my membership"}
              </Link>
            </Button>
            <Button variant="ghost" onClick={() => setOpen(false)}>Not now</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

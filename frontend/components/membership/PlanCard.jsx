"use client";

import { Check, Crown, Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { discountLabel } from "@/services/membership.service";

const ACTION_LABEL = { join: "Join", renew: "Renew", upgrade: "Upgrade", unavailable: "Not available" };

/**
 * One plan as customers see it. `plan.quote` (from the API) says what happens if they take it now;
 * when signed out it's null and the button invites them to sign in.
 */
export function PlanCard({ plan, current, onChoose, busy, signedOut }) {
  const q = plan.quote;
  const accent = plan.badge_color || "var(--primary)";
  const months = Math.round(plan.duration_days / 30);
  const period = plan.duration_days % 365 === 0 ? `${plan.duration_days / 365} year${plan.duration_days > 365 ? "s" : ""}`
    : months >= 1 && plan.duration_days % 30 === 0 ? `${months} month${months > 1 ? "s" : ""}` : `${plan.duration_days} days`;

  return (
    <article aria-label={`${plan.name} plan`}
      className={cn("relative flex flex-col rounded-2xl border bg-card p-6 shadow-xs", plan.is_recommended && "ring-2 ring-primary", current && "ring-2 ring-[oklch(0.6_0.13_155)]")}>
      {plan.is_recommended && !current && (
        <span className="absolute -top-3 left-6 inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-0.5 text-xs font-medium text-primary-foreground">
          <Sparkles className="size-3" /> Recommended
        </span>
      )}
      {current && (
        <span className="absolute -top-3 left-6 rounded-full bg-[oklch(0.6_0.13_155)] px-2.5 py-0.5 text-xs font-medium text-white">Your plan</span>
      )}
      <div className="flex items-center gap-2">
        <span className="grid size-9 place-items-center rounded-full" style={{ background: `color-mix(in oklch, ${accent} 18%, transparent)`, color: accent }}>
          <Crown className="size-4.5" />
        </span>
        <h3 className="text-lg font-semibold">{plan.name}</h3>
      </div>
      {plan.description && <p className="mt-2 text-sm text-muted-foreground">{plan.description}</p>}
      <p className="mt-5">
        <span className="text-3xl font-semibold tracking-tight tabular">{Number(plan.fee) === 0 ? "Free" : formatMoney(plan.fee)}</span>
        <span className="text-sm text-muted-foreground"> / {period}</span>
      </p>
      {Number(plan.fee) > 0 && <p className="text-xs text-muted-foreground">Includes {Number(plan.fee_gst_rate)}% GST ({formatMoney(plan.fee_gst)})</p>}

      <ul className="mt-5 grid gap-2 text-sm">
        <li className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-primary" /> {discountLabel(plan.discount_type, plan.discount_value)} on member-priced items</li>
        {plan.max_discount_per_order && <li className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-primary" /> Save up to {formatMoney(plan.max_discount_per_order)} per order</li>}
        {plan.benefits.map((b) => <li key={b} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-primary" /> {b}</li>)}
      </ul>

      <div className="mt-auto pt-6">
        {q && q.action === "upgrade" && q.allowed && Number(q.credit) > 0 && (
          <p className="mb-2 text-xs text-muted-foreground">
            {formatMoney(q.credit)} credit for the unused part of your plan · you pay <span className="font-medium text-foreground">{formatMoney(q.amount_due)}</span>
          </p>
        )}
        {q && !q.allowed && q.reason && <p className="mb-2 text-xs text-muted-foreground">{q.reason}</p>}
        <Button className="w-full" variant={plan.is_recommended ? "default" : "outline"} disabled={busy || (q && !q.allowed)}
          onClick={() => onChoose(plan)}>
          {busy && <Loader2 className="animate-spin" />}
          {signedOut ? "Sign in to join" : q ? `${ACTION_LABEL[q.action]} ${plan.name}` : `Join ${plan.name}`}
        </Button>
      </div>
    </article>
  );
}

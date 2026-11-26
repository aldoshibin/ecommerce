"use client";

import { useCallback, useRef, useState } from "react";
import { CreditCard, Landmark, Loader2, ShieldAlert, Smartphone, Wallet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { paymentService } from "@/services/order.service";

const RZP_SRC = "https://checkout.razorpay.com/v1/checkout.js";
let rzpLoading = null;

function loadRazorpay() {
  if (typeof window !== "undefined" && window.Razorpay) return Promise.resolve(window.Razorpay);
  if (!rzpLoading) {
    rzpLoading = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = RZP_SRC;
      s.async = true;
      s.onload = () => resolve(window.Razorpay);
      s.onerror = () => {
        rzpLoading = null;
        reject(new Error("Couldn't load the payment window. Check your connection and try again."));
      };
      document.body.appendChild(s);
    });
  }
  return rzpLoading;
}

/** The browser only relays what the gateway returned; the server checks the signature and asks the gateway. */
async function confirm(cb) {
  try {
    await paymentService.verify(cb);
    return { status: "paid" };
  } catch (err) {
    return { status: "failed", message: apiErrorMessage(err) };
  }
}

const METHODS = [
  { code: "upi", label: "UPI", icon: Smartphone },
  { code: "card", label: "Credit / debit card", icon: CreditCard },
  { code: "netbanking", label: "Net banking", icon: Landmark },
  { code: "wallet", label: "Wallet", icon: Wallet },
];

/** Development stand-in for Razorpay's window (PAYMENT_GATEWAY=fake). Clearly labelled; no money moves. */
function TestGatewayDialog({ session, onDone }) {
  const [method, setMethod] = useState("upi");
  const [busy, setBusy] = useState(null);
  const run = async (outcome) => {
    setBusy(outcome);
    try {
      const r = await paymentService.fakeCheckout(session.gateway_order_id, outcome, method);
      if (r.error) {
        await paymentService.failed({ razorpay_order_id: session.gateway_order_id, razorpay_payment_id: r.error.metadata.payment_id,
          reason: r.error.description }).catch(() => {});
        onDone({ status: "failed", message: r.error.description });
      } else {
        onDone(await confirm(r));
      }
    } catch (err) {
      onDone({ status: "failed", message: apiErrorMessage(err) });
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onDone({ status: "dismissed" })}>
      <DialogContent className="sm:max-w-md" data-testid="test-gateway">
        <DialogHeader>
          <DialogTitle>Pay {formatMoney(session.amount_display)}</DialogTitle>
          <DialogDescription>{session.name} · {session.description}</DialogDescription>
        </DialogHeader>
        <p className="flex items-start gap-2 rounded-lg bg-warning/15 px-3 py-2 text-xs">
          <ShieldAlert className="mt-0.5 size-4 shrink-0" /> Test payment gateway. No real money is charged. Set up Razorpay keys to take real payments.
        </p>
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-medium">Pay with</legend>
          {METHODS.map(({ code, label, icon: Icon }) => (
            <label key={code} className={cn("flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 text-sm", method === code && "border-primary bg-primary/5")}>
              <input type="radio" name="test-method" value={code} checked={method === code} onChange={() => setMethod(code)} className="accent-[var(--primary)]" />
              <Icon className="size-4 text-muted-foreground" /> {label}
            </label>
          ))}
        </fieldset>
        <DialogFooter className="gap-2 sm:justify-between">
          <Button variant="ghost" onClick={() => run("failure")} disabled={!!busy}>
            {busy === "failure" && <Loader2 className="animate-spin" />} Simulate a failed payment
          </Button>
          <Button onClick={() => run("success")} disabled={!!busy} data-testid="test-pay">
            {busy === "success" && <Loader2 className="animate-spin" />} Pay {formatMoney(session.amount_display)}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * const { pay, dialog } = usePayment();   …   const result = await pay(session);   …   {dialog}
 * `session` comes from the server (POST /orders/{id}/pay or /payments/membership/{id}).
 * Resolves to { status: "paid" | "failed" | "dismissed", message? }. Only the server decides "paid".
 */
export function usePayment() {
  const [test, setTest] = useState(null);
  const resolver = useRef(null);

  const pay = useCallback((session) => new Promise((resolve) => {
    if (session.gateway === "fake") {
      resolver.current = resolve;
      setTest(session);
      return;
    }
    loadRazorpay().then((Razorpay) => {
      let lastFailure = null;
      let settled = false;
      const done = (r) => {
        if (!settled) {
          settled = true;
          resolve(r);
        }
      };
      const rzp = new Razorpay({
        key: session.key_id, amount: session.amount, currency: session.currency, name: session.name, description: session.description,
        order_id: session.gateway_order_id, prefill: session.prefill, theme: { color: "#2f6b4f" },
        handler: async (resp) => done(await confirm(resp)),
        modal: { ondismiss: () => done(lastFailure ?? { status: "dismissed" }), confirm_close: true },
      });
      rzp.on("payment.failed", (resp) => {
        lastFailure = { status: "failed", message: resp.error?.description || "Payment failed" };
        paymentService.failed({ razorpay_order_id: session.gateway_order_id, razorpay_payment_id: resp.error?.metadata?.payment_id,
          reason: resp.error?.description }).catch(() => {});
      });
      rzp.open();
    }).catch((e) => resolve({ status: "failed", message: e.message }));
  }), []);

  const dialog = test && (
    <TestGatewayDialog session={test} onDone={(r) => {
      setTest(null);
      resolver.current?.(r);
      resolver.current = null;
    }} />
  );
  return { pay, dialog };
}

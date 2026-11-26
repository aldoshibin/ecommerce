"use client";

import { useState } from "react";
import { Loader2, MapPin, RotateCcw, Store, Truck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatMoney } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { deliveryService } from "@/services/fulfilment.service";

/** Product page: delivery charges, pickup, returns, and "Does it deliver to my PIN code?". */
export function DeliveryCheck() {
  const { data: info } = useApiQuery(deliveryService.info);
  const [pin, setPin] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const std = info?.methods?.[0];
  const check = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      setResult(await deliveryService.check(pin.trim(), std?.id));
    } catch (err) {
      setResult({ serviceable: false, message: apiErrorMessage(err) });
    } finally {
      setBusy(false);
    }
  };
  if (!info) return null;
  return (
    <div className="grid gap-3 rounded-2xl border bg-card p-4 text-sm" aria-label="Delivery" data-testid="delivery-check">
      <form onSubmit={check} className="flex flex-wrap items-center gap-2">
        <label htmlFor="pin-check" className="flex items-center gap-2 font-medium"><MapPin className="size-4 text-primary" /> Deliver to</label>
        <Input id="pin-check" inputMode="numeric" maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
          placeholder="PIN code" className="h-9 w-28" aria-describedby={result ? "pin-result" : undefined} />
        <Button type="submit" size="sm" variant="outline" disabled={pin.length !== 6 || busy}>{busy && <Loader2 className="animate-spin" />} Check</Button>
      </form>
      {result && (
        <p id="pin-result" role="status" className={cn("font-medium", result.serviceable ? "text-[oklch(0.42_0.12_155)]" : "text-destructive")}>
          {result.message}{result.serviceable && !result.cod_available ? " · Pay online only (no cash on delivery)" : ""}
        </p>
      )}
      <ul className="grid gap-1.5 text-muted-foreground">
        {std && (
          <li className="flex items-center gap-2"><Truck className="size-4" />
            {std.name}: {Number(std.charge) ? formatMoney(std.charge) : "free"}{std.free_above ? `, free on orders of ${formatMoney(std.free_above)} or more` : ""}
          </li>
        )}
        {info.pickup_enabled && <li className="flex items-center gap-2"><Store className="size-4" /> Free pickup from the store</li>}
        {info.return_window_days > 0 && <li className="flex items-center gap-2"><RotateCcw className="size-4" /> Easy returns within {info.return_window_days} days of delivery</li>}
      </ul>
    </div>
  );
}

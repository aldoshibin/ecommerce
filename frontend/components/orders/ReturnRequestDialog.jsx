"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { QtyStepper } from "@/components/store/AddToCart";
import { ProductImage } from "@/components/store/ProductCard";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { accountDocsService } from "@/services/fulfilment.service";

/**
 * Customer picks items, quantities and a reason. The refund shown afterwards is worked out by the server
 * from the order (the estimate here is only "price paid per unit", for orientation).
 */
export function ReturnRequestDialog({ orderId, open, onOpenChange, onDone }) {
  const [info, setInfo] = useState(null);
  const [qty, setQty] = useState({});
  const [reason, setReason] = useState("");
  const [comments, setComments] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    accountDocsService.returnable(orderId).then((r) => alive && setInfo(r)).catch((e) => alive && setError(apiErrorMessage(e)));
    return () => {
      alive = false;
    };
  }, [open, orderId]);

  const chosen = Object.entries(qty).filter(([, n]) => n > 0);
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await accountDocsService.requestReturn(orderId, {
        items: chosen.map(([id, n]) => ({ order_item_id: Number(id), quantity: String(n) })), reason, comments: comments.trim() || null,
      });
      toast.success(`Return ${r.number} requested`, { description: `Refund of ${formatMoney(r.refund_amount)} once we receive the items.` });
      onOpenChange(false);
      onDone(r);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg" data-testid="return-dialog">
        <DialogHeader>
          <DialogTitle>Return items</DialogTitle>
          <DialogDescription>
            {info?.window_ends ? `You can return items until ${formatDate(info.window_ends)}.` : "Choose what you'd like to send back."}
          </DialogDescription>
        </DialogHeader>
        {!info ? (error ? <p className="text-sm text-destructive">{error}</p> : <Loader2 className="mx-auto animate-spin" />) : !info.can_return ? (
          <p className="text-sm text-muted-foreground">{info.reason}</p>
        ) : (
          <div className="grid gap-5">
            <ul className="grid gap-3" aria-label="Items in this order">
              {info.items.map((it) => {
                const max = Number(it.returnable_qty);
                return (
                  <li key={it.order_item_id} className="flex items-center gap-3">
                    <span className="size-12 shrink-0 rounded-lg border bg-white p-1"><ProductImage image={it.image_url ? { thumb_url: it.image_url } : null} alt="" className="size-full" /></span>
                    <span className="flex-1 text-sm">
                      <span className="block font-medium">{it.name}</span>
                      <span className="text-xs text-muted-foreground">{it.returnable ? `${formatMoney(it.unit_price)} each · up to ${it.returnable_qty}` : it.note || "Already returned"}</span>
                    </span>
                    {it.returnable && (
                      <QtyStepper size="sm" min={0} max={max} value={qty[it.order_item_id] ?? 0} label={`Return quantity of ${it.name}`}
                        onChange={(n) => setQty((q) => ({ ...q, [it.order_item_id]: n }))} />
                    )}
                  </li>
                );
              })}
            </ul>
            <div className="grid gap-1.5">
              <Label htmlFor="return-reason">Reason</Label>
              <select id="return-reason" value={reason} onChange={(e) => setReason(e.target.value)} className="h-10 rounded-md border bg-card px-3 text-sm">
                <option value="">Choose a reason</option>
                {info.reasons.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
              </select>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="return-comments">Details {reason === "other" ? "" : "(optional)"}</Label>
              <Textarea id="return-comments" rows={3} maxLength={1000} value={comments} onChange={(e) => setComments(e.target.value)}
                placeholder="What went wrong? This helps us sort it out quickly." />
            </div>
            {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>Close</Button>
          {info?.can_return && (
            <Button onClick={submit} disabled={busy || !chosen.length || !reason || (reason === "other" && !comments.trim())} data-testid="submit-return">
              {busy && <Loader2 className="animate-spin" />} Request return
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

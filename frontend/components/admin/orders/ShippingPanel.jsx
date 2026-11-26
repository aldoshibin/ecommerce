"use client";

import { useState } from "react";
import Link from "next/link";
import { Loader2, Send, Truck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ShipmentDetails } from "@/components/orders/FulfilmentBits";
import { useApiQuery } from "@/hooks/useApiQuery";
import { apiErrorMessage } from "@/lib/utils";
import { fulfilmentAdminService } from "@/services/fulfilment.service";

const errorsOf = (err) => Object.fromEntries((err?.response?.data?.errors ?? []).map((x) => [x.field, x.message]));
const fetchPartners = () => fulfilmentAdminService.partners({ active: true });

/** Packed home-delivery order: hand it to a delivery partner with the tracking number. */
function ShipForm({ order, onDone }) {
  const { data: partners } = useApiQuery(fetchPartners);
  const [form, setForm] = useState({ partner_id: "", tracking_number: "", expected_by: "", note: "" });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const partnerId = form.partner_id || (partners?.length === 1 ? String(partners[0].id) : "");
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      const o = await fulfilmentAdminService.ship(order.id, {
        partner_id: Number(partnerId), tracking_number: form.tracking_number.trim(), expected_by: form.expected_by || null, note: form.note.trim() || null,
      });
      toast.success("Order shipped");
      onDone(o);
    } catch (err) {
      const fe = errorsOf(err);
      setErrors(fe);
      if (!Object.keys(fe).length) toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  if (partners && partners.length === 0) {
    return <p className="text-sm text-muted-foreground">Add a delivery partner first in <Link href="/admin/shipping?tab=partners" className="text-primary hover:underline">Shipping → Delivery partners</Link>.</p>;
  }
  return (
    <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2" data-testid="ship-form">
      <div className="grid gap-1.5">
        <Label htmlFor="ship-partner">Delivery partner</Label>
        <select id="ship-partner" value={partnerId} onChange={set("partner_id")} className="h-9 rounded-md border bg-card px-3 text-sm" required>
          <option value="">Choose…</option>
          {partners?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        {errors.partner_id && <p className="text-xs text-destructive">{errors.partner_id}</p>}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="ship-tracking">Tracking / AWB number</Label>
        <Input id="ship-tracking" value={form.tracking_number} onChange={set("tracking_number")} required aria-invalid={!!errors.tracking_number} />
        {errors.tracking_number && <p className="text-xs text-destructive">{errors.tracking_number}</p>}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="ship-expected">Expected delivery (optional)</Label>
        <Input id="ship-expected" type="date" value={form.expected_by} onChange={set("expected_by")} aria-invalid={!!errors.expected_by} />
        {errors.expected_by && <p className="text-xs text-destructive">{errors.expected_by}</p>}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="ship-note">Note (optional)</Label>
        <Input id="ship-note" value={form.note} onChange={set("note")} maxLength={255} placeholder="e.g. 2 boxes" />
      </div>
      <Button type="submit" className="justify-self-start sm:col-span-2" disabled={busy || !partnerId || !form.tracking_number.trim()} data-testid="ship-order">
        {busy ? <Loader2 className="animate-spin" /> : <Truck />} Mark as shipped
      </Button>
    </form>
  );
}

/** A delivery update from the partner (out for delivery, delivered, returned to sender…). */
function UpdateForm({ order, onDone }) {
  const next = order.shipment.next_events;
  const [status, setStatus] = useState(next[0]?.code ?? "");
  const [location, setLocation] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  if (!next.length) return null;
  const rto = status === "returned_to_origin";
  return (
    <form className="grid gap-3 rounded-xl border bg-muted/30 p-4 sm:grid-cols-3" data-testid="shipment-update" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try {
        const o = await fulfilmentAdminService.shipmentEvent(order.id, { status, location: location.trim() || null, note: note.trim() || null });
        setLocation("");
        setNote("");
        toast.success("Delivery update added");
        onDone(o);
      } catch (err) {
        toast.error(apiErrorMessage(err));
      } finally {
        setBusy(false);
      }
    }}>
      <div className="grid gap-1.5">
        <Label htmlFor="evt-status">Update</Label>
        <select id="evt-status" value={status} onChange={(e) => setStatus(e.target.value)} className="h-9 rounded-md border bg-card px-3 text-sm">
          {next.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="evt-location">Location (optional)</Label>
        <Input id="evt-location" value={location} onChange={(e) => setLocation(e.target.value)} maxLength={120} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="evt-note">Note (optional)</Label>
        <Input id="evt-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={255} />
      </div>
      {rto && <p className="text-xs text-destructive sm:col-span-3">Returned to sender cancels the order: stock goes back, the invoice is reversed with a credit note and online payments are refunded.</p>}
      <Button type="submit" variant={rto ? "destructive" : "default"} className="justify-self-start sm:col-span-3" disabled={busy} data-testid="add-update">
        {busy ? <Loader2 className="animate-spin" /> : <Send />} Add update
      </Button>
    </form>
  );
}

export function ShippingPanel({ order, onUpdated }) {
  if (order.shipping_method !== "delivery") return null;
  if (!order.shipment && !order.can_ship) return null;
  return (
    <div className="grid gap-4">
      {order.can_ship && <ShipForm order={order} onDone={onUpdated} />}
      {order.shipment && (
        <>
          <ShipmentDetails shipment={order.shipment} deliveryDays={order.delivery_days} />
          <UpdateForm key={order.shipment.status + order.shipment.events.length} order={order} onDone={onUpdated} />
        </>
      )}
    </div>
  );
}

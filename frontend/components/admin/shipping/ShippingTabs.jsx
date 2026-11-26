"use client";

import { useCallback, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ShipmentStatusBadge } from "@/components/orders/FulfilmentBits";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDate, formatMoney } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { SHIPMENT_STATUS, deliveryService, fulfilmentAdminService as svc } from "@/services/fulfilment.service";

const errorsOf = (err) => Object.fromEntries((err?.response?.data?.errors ?? []).map((x) => [x.field, x.message]));

function Field({ id, label, error, hint, children }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function ToggleRow({ id, label, checked, onChange }) {
  return (
    <label htmlFor={id} className="flex items-center justify-between gap-3 text-sm">
      {label}<Switch id={id} checked={checked} onCheckedChange={onChange} />
    </label>
  );
}

/** Generic create/edit dialog: `fields` render inputs bound to `form`; errors come back per field from the API. */
function EditDialog({ title, description, open, onOpenChange, initial, onSave, children }) {
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      await onSave(form);
      onOpenChange(false);
    } catch (err) {
      const fe = errorsOf(err);
      setErrors(fe);
      if (!Object.keys(fe).length) toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader><DialogTitle>{title}</DialogTitle>{description && <DialogDescription>{description}</DialogDescription>}</DialogHeader>
        <form id="edit-form" onSubmit={submit} className="grid gap-4">{children({ form, setForm, errors })}</form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>Cancel</Button>
          <Button type="submit" form="edit-form" disabled={busy}>{busy && <Loader2 className="animate-spin" />} Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ delivery methods
const EMPTY_METHOD = { name: "", description: "", charge: "40.00", free_above: "", days_min: 2, days_max: 5, cod_allowed: true, is_active: true, is_default: false, sort_order: 0 };

export function MethodsTab() {
  const { data, error, reload } = useApiQuery(svc.methods);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const save = async (f) => {
    const body = { ...f, description: f.description || null, free_above: f.free_above === "" ? null : f.free_above,
      days_min: Number(f.days_min), days_max: Number(f.days_max), sort_order: Number(f.sort_order) };
    if (editing.id) await svc.updateMethod(editing.id, body);
    else await svc.createMethod(body);
    toast.success("Delivery method saved");
    reload();
  };
  if (error) return <p className="text-sm text-destructive">{error}</p>;
  return (
    <div className="grid gap-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Charges include GST. The default method is pre-selected at checkout.</p>
        <Button onClick={() => setEditing(EMPTY_METHOD)} data-testid="add-method"><Plus /> Add method</Button>
      </div>
      {!data ? <Skeleton className="h-40 rounded-xl" /> : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="Delivery methods">
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Method</TableHead><TableHead className="text-right">Charge</TableHead><TableHead className="text-right">Free from</TableHead>
              <TableHead>Delivery time</TableHead><TableHead>COD</TableHead><TableHead>Status</TableHead><TableHead className="pr-4" />
            </TableRow></TableHeader>
            <TableBody>
              {data.map((m) => (
                <TableRow key={m.id}>
                  <TableCell className="pl-4"><p className="font-medium">{m.name}{m.is_default && <span className="ml-2 text-xs text-primary">Default</span>}</p>
                    {m.description && <p className="text-xs text-muted-foreground">{m.description}</p>}</TableCell>
                  <TableCell className="text-right tabular">{Number(m.charge) ? formatMoney(m.charge) : "Free"}</TableCell>
                  <TableCell className="text-right tabular">{m.free_above ? formatMoney(m.free_above) : "—"}</TableCell>
                  <TableCell className="text-sm">{m.days_min === m.days_max ? `${m.days_min} days` : `${m.days_min}–${m.days_max} days`}</TableCell>
                  <TableCell className="text-sm">{m.cod_allowed ? "Yes" : "No"}</TableCell>
                  <TableCell><StatusBadge tone={m.is_active ? "success" : "muted"}>{m.is_active ? "Active" : "Off"}</StatusBadge></TableCell>
                  <TableCell className="pr-4 text-right whitespace-nowrap">
                    <Button size="icon" variant="ghost" aria-label={`Edit ${m.name}`} onClick={() => setEditing({ ...m, free_above: m.free_above ?? "", description: m.description ?? "" })}><Pencil /></Button>
                    <Button size="icon" variant="ghost" aria-label={`Delete ${m.name}`} onClick={() => setRemoving(m)}><Trash2 /></Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {editing && (
        <EditDialog title={editing.id ? `Edit ${editing.name}` : "New delivery method"} open onOpenChange={(o) => !o && setEditing(null)} initial={editing} onSave={save}>
          {({ form, setForm, errors }) => {
            const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
            return (
              <>
                <Field id="m-name" label="Name" error={errors.name}><Input id="m-name" value={form.name} onChange={set("name")} required /></Field>
                <Field id="m-desc" label="Description (shown at checkout)" error={errors.description}><Input id="m-desc" value={form.description} onChange={set("description")} /></Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field id="m-charge" label="Charge (₹, incl. GST)" error={errors.charge}><Input id="m-charge" inputMode="decimal" value={form.charge} onChange={set("charge")} /></Field>
                  <Field id="m-free" label="Free from (₹)" error={errors.free_above} hint="Blank = never free"><Input id="m-free" inputMode="decimal" value={form.free_above} onChange={set("free_above")} /></Field>
                  <Field id="m-min" label="Earliest (days)" error={errors.days_min}><Input id="m-min" type="number" min={0} value={form.days_min} onChange={set("days_min")} /></Field>
                  <Field id="m-max" label="Latest (days)" error={errors.days_max || errors._}><Input id="m-max" type="number" min={0} value={form.days_max} onChange={set("days_max")} /></Field>
                </div>
                <Field id="m-sort" label="Order in the list" error={errors.sort_order}><Input id="m-sort" type="number" min={0} value={form.sort_order} onChange={set("sort_order")} className="w-28" /></Field>
                <ToggleRow id="m-cod" label="Cash on delivery allowed" checked={form.cod_allowed} onChange={(v) => setForm((f) => ({ ...f, cod_allowed: v }))} />
                <ToggleRow id="m-active" label="Active" checked={form.is_active} onChange={(v) => setForm((f) => ({ ...f, is_active: v }))} />
                <ToggleRow id="m-default" label="Default at checkout" checked={form.is_default} onChange={(v) => setForm((f) => ({ ...f, is_default: v }))} />
                {errors.is_active && <p className="text-sm text-destructive">{errors.is_active}</p>}
              </>
            );
          }}
        </EditDialog>
      )}
      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title={`Delete ${removing?.name}?`} destructive confirmLabel="Delete"
        description="Methods already used on orders can't be deleted — switch them off instead."
        onConfirm={async () => { try { await svc.deleteMethod(removing.id); toast.success("Deleted"); reload(); } catch (e) { toast.error(apiErrorMessage(e)); throw e; } }} />
    </div>
  );
}

// ------------------------------------------------------------------ PIN codes
function parsePins(text) {
  // one per line: PIN[, city[, state code[, cod yes/no[, extra days]]]]
  return text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).map((l) => {
    const [pincode, city, state, cod, extra] = l.split(/[,\t]/).map((x) => x?.trim());
    return { pincode, city: city || null, state_code: state || null, cod_available: !/^(n|no|false|0)$/i.test(cod || "yes"), extra_days: Number(extra || 0) || 0, is_active: true };
  });
}

export function PincodesTab() {
  const { data: info } = useApiQuery(deliveryService.info);
  const list = useListQuery(svc.pincodes, { filters: {} });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const columns = [
    { key: "pin", header: "PIN code", cell: (p) => <span className="font-mono">{p.pincode}</span> },
    { key: "city", header: "City", cell: (p) => p.city ?? "—" },
    { key: "state", header: "State", cell: (p) => p.state_code ?? "—" },
    { key: "cod", header: "COD", cell: (p) => (p.cod_available ? "Yes" : "No") },
    { key: "extra", header: "Extra days", cell: (p) => p.extra_days },
    { key: "status", header: "Status", cell: (p) => <StatusBadge tone={p.is_active ? "success" : "muted"}>{p.is_active ? "Delivering" : "Paused"}</StatusBadge> },
    { key: "del", header: "", cell: (p) => <Button size="icon" variant="ghost" aria-label={`Remove ${p.pincode}`} onClick={async () => {
      try { await svc.deletePincode(p.id); list.reload(); } catch (e) { toast.error(apiErrorMessage(e)); }
    }}><Trash2 /></Button> },
  ];
  return (
    <div className="grid gap-4">
      <p className="rounded-xl border bg-muted/40 px-4 py-3 text-sm">
        {info?.restrict_to_pincodes ? "The store delivers only to the PIN codes below." : "The store currently delivers to every PIN code. The list below is used only when “Deliver only to listed PIN codes” is on in Settings → Shipping; COD and extra days apply either way only to listed codes."}
      </p>
      <form className="grid gap-2 rounded-xl border bg-card p-4" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const r = await svc.savePincodes(parsePins(text));
          toast.success(`${r.added} added, ${r.updated} updated`);
          setText("");
          list.reload();
        } catch (err) {
          setError(err?.response?.data?.errors?.[0]?.message || apiErrorMessage(err));
        } finally {
          setBusy(false);
        }
      }}>
        <Label htmlFor="pins">Add or update PIN codes</Label>
        <Textarea id="pins" rows={4} value={text} onChange={(e) => setText(e.target.value)} className="font-mono text-sm"
          placeholder={"One per line: PIN, city, state code, COD (yes/no), extra days\n560001, Bengaluru, 29, yes, 0\n560034"} />
        {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
        <Button type="submit" className="justify-self-start" disabled={busy || !text.trim()}>{busy && <Loader2 className="animate-spin" />} Save PIN codes</Button>
      </form>
      <DataTable label="PIN codes" columns={columns} list={list} searchPlaceholder="PIN code or city" emptyTitle="No PIN codes listed" />
    </div>
  );
}

// ------------------------------------------------------------------ partners
const EMPTY_PARTNER = { name: "", contact_phone: "", contact_email: "", tracking_url: "", notes: "", is_active: true };

export function PartnersTab() {
  const fetcher = useCallback(() => svc.partners(), []);
  const { data, error, reload } = useApiQuery(fetcher);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const save = async (f) => {
    const body = Object.fromEntries(Object.entries(f).filter(([k]) => k in EMPTY_PARTNER).map(([k, v]) => [k, v === "" ? null : v]));
    if (editing.id) await svc.updatePartner(editing.id, body);
    else await svc.createPartner(body);
    toast.success("Delivery partner saved");
    reload();
  };
  if (error) return <p className="text-sm text-destructive">{error}</p>;
  return (
    <div className="grid gap-4">
      <div className="flex justify-end"><Button onClick={() => setEditing(EMPTY_PARTNER)} data-testid="add-partner"><Plus /> Add partner</Button></div>
      {!data ? <Skeleton className="h-40 rounded-xl" /> : data.length === 0 ? <p className="text-sm text-muted-foreground">No delivery partners yet. Add your courier(s) to start shipping.</p> : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="Delivery partners">
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Partner</TableHead><TableHead>Contact</TableHead><TableHead>Tracking link</TableHead><TableHead className="text-right">Shipments</TableHead>
              <TableHead>Status</TableHead><TableHead className="pr-4" />
            </TableRow></TableHeader>
            <TableBody>
              {data.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="pl-4 font-medium">{p.name}{p.notes && <p className="text-xs font-normal text-muted-foreground">{p.notes}</p>}</TableCell>
                  <TableCell className="text-sm">{[p.contact_phone, p.contact_email].filter(Boolean).join(" · ") || "—"}</TableCell>
                  <TableCell className="max-w-64 truncate font-mono text-xs">{p.tracking_url ?? "—"}</TableCell>
                  <TableCell className="text-right tabular">{p.shipments}</TableCell>
                  <TableCell><StatusBadge tone={p.is_active ? "success" : "muted"}>{p.is_active ? "Active" : "Off"}</StatusBadge></TableCell>
                  <TableCell className="pr-4 text-right whitespace-nowrap">
                    <Button size="icon" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => setEditing(Object.fromEntries(Object.entries(p).map(([k, v]) => [k, v ?? ""])))}><Pencil /></Button>
                    <Button size="icon" variant="ghost" aria-label={`Delete ${p.name}`} onClick={() => setRemoving(p)}><Trash2 /></Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {editing && (
        <EditDialog title={editing.id ? `Edit ${editing.name}` : "New delivery partner"} open onOpenChange={(o) => !o && setEditing(null)} initial={editing} onSave={save}>
          {({ form, setForm, errors }) => {
            const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
            return (
              <>
                <Field id="p-name" label="Name" error={errors.name}><Input id="p-name" value={form.name} onChange={set("name")} required /></Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field id="p-phone" label="Phone" error={errors.contact_phone}><Input id="p-phone" value={form.contact_phone} onChange={set("contact_phone")} /></Field>
                  <Field id="p-email" label="Email" error={errors.contact_email}><Input id="p-email" type="email" value={form.contact_email} onChange={set("contact_email")} /></Field>
                </div>
                <Field id="p-url" label="Tracking link" error={errors.tracking_url} hint="e.g. https://www.bluedart.com/track?awb={tracking}">
                  <Input id="p-url" value={form.tracking_url} onChange={set("tracking_url")} className="font-mono text-sm" />
                </Field>
                <Field id="p-notes" label="Notes" error={errors.notes}><Input id="p-notes" value={form.notes} onChange={set("notes")} /></Field>
                <ToggleRow id="p-active" label="Active" checked={form.is_active} onChange={(v) => setForm((f) => ({ ...f, is_active: v }))} />
              </>
            );
          }}
        </EditDialog>
      )}
      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title={`Delete ${removing?.name}?`} destructive confirmLabel="Delete"
        description="Partners with shipments can't be deleted — switch them off instead."
        onConfirm={async () => { try { await svc.deletePartner(removing.id); toast.success("Deleted"); reload(); } catch (e) { toast.error(apiErrorMessage(e)); throw e; } }} />
    </div>
  );
}

// ------------------------------------------------------------------ shipments
const STATUS_OPTIONS = [{ value: "", label: "Any status" }, ...Object.entries(SHIPMENT_STATUS).map(([value, s]) => ({ value, label: s.label }))];

export function ShipmentsTab() {
  const router = useRouter();
  const list = useListQuery(svc.shipments, { filters: { status: "" } });
  const columns = [
    { key: "order", header: "Order", cell: (s) => <div><p className="font-mono text-sm">{s.order_number}</p><p className="text-xs text-muted-foreground">{s.customer} · {s.city} {s.pincode}</p></div> },
    { key: "partner", header: "Partner", cell: (s) => <div className="text-sm"><p>{s.partner}</p><p className="font-mono text-xs text-muted-foreground">{s.tracking_number}</p></div> },
    { key: "shipped", header: "Shipped", cell: (s) => <span className="text-sm whitespace-nowrap">{formatDate(s.shipped_at)}</span> },
    { key: "expected", header: "Expected", cell: (s) => <span className={s.late ? "text-sm font-medium text-destructive" : "text-sm"}>{s.expected_by ? formatDate(s.expected_by) : "—"}{s.late ? " · late" : ""}</span> },
    { key: "status", header: "Status", cell: (s) => <ShipmentStatusBadge status={s.status} /> },
  ];
  return (
    <DataTable label="Shipments" columns={columns} list={list} searchPlaceholder="Order no. or tracking no." emptyTitle="No shipments yet"
      emptyDescription="Ship a packed order from its order page." onRowClick={(s) => router.push(`/admin/orders/${s.order_id}`)}
      filters={<FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={STATUS_OPTIONS} />} />
  );
}

// ------------------------------------------------------------------ report
const iso = (d) => d.toISOString().slice(0, 10);

export function ReportTab() {
  const [range, setRange] = useState(() => {
    const to = new Date();
    return { date_from: iso(new Date(to.getTime() - 29 * 86400000)), date_to: iso(to) };
  });
  const fetcher = useCallback(() => svc.report(range), [range]);
  const { data, error } = useApiQuery(fetcher);
  const tile = (label, value, testId) => (
    <div className="rounded-xl border bg-card p-4" data-testid={testId}><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-xl font-semibold tabular">{value ?? "…"}</p></div>
  );
  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end gap-3">
        <Field id="r-from" label="From"><Input id="r-from" type="date" value={range.date_from} onChange={(e) => setRange((r) => ({ ...r, date_from: e.target.value }))} className="w-40" /></Field>
        <Field id="r-to" label="To"><Input id="r-to" type="date" value={range.date_to} onChange={(e) => setRange((r) => ({ ...r, date_to: e.target.value }))} className="w-40" /></Field>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {tile("Shipments", data?.shipments, "rep-shipments")}
        {tile("Delivered", data?.by_status?.delivered ?? (data ? 0 : null))}
        {tile("Late", data?.late)}
        {tile("Avg. days to deliver", data ? (data.avg_days_to_deliver ?? "—") : null)}
        {tile("Delivery charges collected", data && formatMoney(data.charges.collected), "rep-collected")}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table aria-label="By delivery partner">
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Partner</TableHead><TableHead className="text-right">Shipped</TableHead><TableHead className="text-right">Delivered</TableHead>
              <TableHead className="text-right">Returned</TableHead><TableHead className="text-right">Late</TableHead><TableHead className="pr-4 text-right">Avg. days</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {data?.partners.length ? data.partners.map((p) => (
                <TableRow key={p.partner}>
                  <TableCell className="pl-4 font-medium">{p.partner}</TableCell><TableCell className="text-right tabular">{p.shipped}</TableCell>
                  <TableCell className="text-right tabular">{p.delivered}</TableCell><TableCell className="text-right tabular">{p.returned_to_origin}</TableCell>
                  <TableCell className="text-right tabular">{p.late}</TableCell><TableCell className="pr-4 text-right tabular">{p.avg_days_to_deliver ?? "—"}</TableCell>
                </TableRow>
              )) : <TableRow><TableCell colSpan={6} className="py-6 text-center text-sm text-muted-foreground">No shipments in this period</TableCell></TableRow>}
            </TableBody>
          </Table>
        </div>
        <div className="grid content-start gap-3 rounded-xl border bg-card p-4 text-sm">
          <p className="font-medium">Delivery charges</p>
          <dl className="grid grid-cols-2 gap-1">
            <dt className="text-muted-foreground">Home-delivery orders</dt><dd className="text-right tabular">{data?.delivery_orders ?? "…"}</dd>
            <dt className="text-muted-foreground">Store pickups</dt><dd className="text-right tabular">{data?.pickup_orders ?? "…"}</dd>
            <dt className="text-muted-foreground">Charged</dt><dd className="text-right tabular">{data && formatMoney(data.charges.charged)}</dd>
            <dt className="text-muted-foreground">Waived (free delivery)</dt><dd className="text-right tabular">{data && formatMoney(data.charges.waived)}</dd>
            <dt className="font-medium">Collected</dt><dd className="text-right font-medium tabular">{data && formatMoney(data.charges.collected)}</dd>
          </dl>
          {data?.by_method.length > 0 && (
            <ul className="grid gap-1 border-t pt-3">
              {data.by_method.map((m) => <li key={m.method} className="flex justify-between"><span>{m.method} ({m.orders})</span><span className="tabular">{formatMoney(m.collected)}</span></li>)}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

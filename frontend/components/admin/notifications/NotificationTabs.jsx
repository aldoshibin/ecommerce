"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Bell, Loader2, Mail, MessageSquare, Pencil, RefreshCw, RotateCcw, Send, Settings } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { membershipService } from "@/services/membership.service";
import { notificationAdminService as svc } from "@/services/notification.service";

const CHANNEL = { in_app: { label: "In-app", Icon: Bell }, email: { label: "Email", Icon: Mail }, sms: { label: "SMS", Icon: MessageSquare } };
const STATUS_TONE = { sent: "success", queued: "info", failed: "danger", skipped: "muted" };
const errorsOf = (err) => Object.fromEntries((err?.response?.data?.errors ?? []).map((x) => [x.field, x.message]));

function Field({ id, label, error, hint, children }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && !error && <p className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p className="text-xs text-destructive" role="alert">{error}</p>}
    </div>
  );
}

// ------------------------------------------------------------------ templates
function TemplateDialog({ tpl, onClose, onSaved }) {
  const [form, setForm] = useState({ subject: tpl.subject ?? "", body: tpl.body, is_active: tpl.is_active, provider_template_id: tpl.provider_template_id ?? "" });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const insert = (ph) => setForm((f) => ({ ...f, body: `${f.body}{${ph}}` }));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    try {
      await svc.updateTemplate(tpl.id, { ...form, subject: tpl.channel === "sms" ? null : form.subject || null, provider_template_id: form.provider_template_id || null });
      toast.success("Template saved");
      onSaved();
      onClose();
    } catch (err) {
      const fe = errorsOf(err);
      setErrors(fe);
      if (!Object.keys(fe).length) toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{tpl.event_label} · {CHANNEL[tpl.channel].label}</DialogTitle>
          <DialogDescription>Placeholders in curly braces are filled in for each customer when the message is sent.</DialogDescription>
        </DialogHeader>
        <form id="tpl-form" onSubmit={save} className="grid gap-4">
          <label htmlFor="tpl-active" className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span><span className="font-medium">Send this message</span><span className="block text-xs text-muted-foreground">Off = customers don&apos;t get it by {CHANNEL[tpl.channel].label.toLowerCase()}</span></span>
            <Switch id="tpl-active" checked={form.is_active} onCheckedChange={(v) => setForm((f) => ({ ...f, is_active: v }))} />
          </label>
          {tpl.channel !== "sms" && (
            <Field id="tpl-subject" label={tpl.channel === "email" ? "Subject" : "Title"} error={errors.subject}>
              <Input id="tpl-subject" value={form.subject} onChange={(e) => setForm((f) => ({ ...f, subject: e.target.value }))} maxLength={200} />
            </Field>
          )}
          <Field id="tpl-body" label="Message" error={errors.body} hint={tpl.channel === "sms" ? `${form.body.length}/480 characters · about ${Math.ceil(form.body.length / 160) || 1} SMS` : undefined}>
            <Textarea id="tpl-body" rows={tpl.channel === "email" ? 9 : 4} value={form.body} onChange={(e) => setForm((f) => ({ ...f, body: e.target.value }))} />
          </Field>
          <div className="flex flex-wrap gap-1.5" aria-label="Insert placeholder">
            {tpl.placeholders.map((p) => (
              <button key={p} type="button" onClick={() => insert(p)} className="rounded-md border bg-muted/50 px-2 py-0.5 font-mono text-xs hover:bg-muted">{`{${p}}`}</button>
            ))}
          </div>
          {tpl.channel === "sms" && (
            <Field id="tpl-dlt" label="DLT template ID (India)" error={errors.provider_template_id}
              hint="Indian SMS must match a template registered on DLT. MSG91 sends using this ID; the text above must match what you registered.">
              <Input id="tpl-dlt" value={form.provider_template_id} onChange={(e) => setForm((f) => ({ ...f, provider_template_id: e.target.value }))} className="font-mono" />
            </Field>
          )}
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" form="tpl-form" disabled={busy}>{busy && <Loader2 className="animate-spin" />} Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function TemplatesTab() {
  const { data, error, reload } = useApiQuery(svc.templates);
  const [editing, setEditing] = useState(null);
  const [testing, setTesting] = useState(null);
  const groups = useMemo(() => {
    const g = [];
    for (const t of data ?? []) {
      let row = g.find((x) => x.event === t.event);
      if (!row) g.push((row = { event: t.event, label: t.event_label, items: {} }));
      row.items[t.channel] = t;
    }
    return g;
  }, [data]);
  const test = async (t) => {
    setTesting(t.id);
    try {
      const r = await svc.testTemplate(t.id);
      toast.success(`Test ${CHANNEL[t.channel].label.toLowerCase()} ${r.status === "sent" ? "sent" : r.status} to ${r.recipient}`);
    } catch (e) {
      toast.error(apiErrorMessage(e));
    } finally {
      setTesting(null);
    }
  };
  if (error) return <p className="text-sm text-destructive">{error}</p>;
  if (!data) return <Skeleton className="h-96 rounded-xl" />;
  return (
    <div className="grid gap-4">
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        Every event can notify the customer in their account, by email and by SMS. Email and SMS can be switched off store-wide in
        <Link href="/admin/settings?group=notifications" className="inline-flex items-center gap-1 text-primary hover:underline"><Settings className="size-3.5" />Settings → Notifications</Link>
      </p>
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-sm" aria-label="Message templates">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr><th className="px-4 py-2 text-left font-medium">Event</th>{Object.entries(CHANNEL).map(([k, c]) => <th key={k} className="px-3 py-2 text-left font-medium">{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.event} className="border-t align-top" data-testid={`tpl-row-${g.event}`}>
                <td className="px-4 py-3 font-medium">{g.label}</td>
                {Object.keys(CHANNEL).map((ch) => {
                  const t = g.items[ch];
                  if (!t) return <td key={ch} className="px-3 py-3 text-muted-foreground">—</td>;
                  return (
                    <td key={ch} className="px-3 py-3">
                      <div className="flex items-center gap-1">
                        <StatusBadge tone={t.is_active ? "success" : "muted"}>{t.is_active ? "On" : "Off"}</StatusBadge>
                        <Button size="icon" variant="ghost" className="size-8" aria-label={`Edit ${g.label} ${CHANNEL[ch].label}`} onClick={() => setEditing(t)}><Pencil /></Button>
                        {ch !== "in_app" && (
                          <Button size="icon" variant="ghost" className="size-8" aria-label={`Send test ${g.label} ${CHANNEL[ch].label}`} disabled={testing === t.id} onClick={() => test(t)}>
                            {testing === t.id ? <Loader2 className="animate-spin" /> : <Send />}
                          </Button>
                        )}
                      </div>
                      <p className="mt-1 line-clamp-2 max-w-56 text-xs text-muted-foreground">{t.subject || t.body}</p>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && <TemplateDialog tpl={editing} onClose={() => setEditing(null)} onSaved={reload} />}
    </div>
  );
}

// ------------------------------------------------------------------ offers (campaigns)
const AUDIENCES = [
  { value: "all", label: "All customers" },
  { value: "members", label: "Active members" },
  { value: "non_members", label: "Customers without a membership" },
  { value: "plan", label: "Members of one plan" },
];

function NewOffer({ onSent }) {
  const { data: plans } = useApiQuery(membershipService.plans);
  const [form, setForm] = useState({ title: "", body: "", link: "/shop", audience: "all", plan_id: "", channels: ["in_app"], sms_template_id: "" });
  const [errors, setErrors] = useState({});
  const [audRaw, setAud] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const planId = form.audience === "plan" ? form.plan_id : "";
  useEffect(() => {
    let live = true;
    if (form.audience === "plan" && !planId) return undefined;
    svc.audience({ audience: form.audience, ...(planId ? { plan_id: planId } : {}) }).then((a) => live && setAud(a)).catch(() => live && setAud(null));
    return () => { live = false; };
  }, [form.audience, planId]);
  const aud = form.audience === "plan" && !planId ? null : audRaw;
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const toggle = (ch) => setForm((f) => ({ ...f, channels: f.channels.includes(ch) ? f.channels.filter((c) => c !== ch) : [...f.channels, ch] }));
  const reach = aud ? { in_app: aud.customers, email: aud.email_enabled ? aud.email_opt_in : 0, sms: aud.sms_enabled ? aud.sms_opt_in : 0 } : {};
  const send = async () => {
    setBusy(true);
    setErrors({});
    try {
      const c = await svc.sendCampaign({ ...form, link: form.link || null, plan_id: form.audience === "plan" ? Number(form.plan_id) || null : null,
        sms_template_id: form.sms_template_id || null });
      const n = c.counts;
      toast.success(`Offer sent: ${n.in_app} in-app, ${n.email} email, ${n.sms} SMS`);
      setForm((f) => ({ ...f, title: "", body: "" }));
      onSent();
    } catch (err) {
      const fe = errorsOf(err);
      setErrors(fe);
      if (!Object.keys(fe).length) toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  };
  return (
    <form className="grid gap-4 rounded-xl border bg-card p-5" onSubmit={(e) => { e.preventDefault(); setConfirming(true); }} aria-label="New offer">
      <h3 className="font-semibold">Send a promotional offer</h3>
      <Field id="c-title" label="Headline" error={errors.title}><Input id="c-title" value={form.title} onChange={set("title")} placeholder="Weekend sale: 10% off ghee & oils" required minLength={3} /></Field>
      <Field id="c-body" label="Message" error={errors.body}><Textarea id="c-body" rows={4} value={form.body} onChange={set("body")} maxLength={1000} required minLength={3} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="c-link" label="Link (optional)" error={errors.link} hint="A page on this site such as /shop?category=… or an https:// link"><Input id="c-link" value={form.link} onChange={set("link")} /></Field>
        <Field id="c-aud" label="Send to" error={errors.audience}>
          <NativeSelect id="c-aud" value={form.audience} onChange={set("audience")}>{AUDIENCES.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}</NativeSelect>
        </Field>
        {form.audience === "plan" && (
          <Field id="c-plan" label="Plan" error={errors.plan_id}>
            <NativeSelect id="c-plan" value={form.plan_id} onChange={set("plan_id")}><option value="">Choose a plan…</option>
              {(plans?.items ?? plans ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</NativeSelect>
          </Field>
        )}
      </div>
      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm font-medium">Channels</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {Object.entries(CHANNEL).map(([k, { label, Icon }]) => {
            const off = aud && ((k === "email" && !aud.email_enabled) || (k === "sms" && !aud.sms_enabled));
            return (
              <label key={k} className={cn("flex items-start gap-2.5 rounded-lg border p-3 text-sm", form.channels.includes(k) && "border-primary bg-primary/5", off && "opacity-60")}>
                <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" checked={form.channels.includes(k)} onChange={() => toggle(k)} aria-label={label} />
                <span><span className="flex items-center gap-1.5 font-medium"><Icon className="size-3.5" />{label}</span>
                  <span className="text-xs text-muted-foreground" data-testid={`reach-${k}`}>
                    {!aud ? "…" : off ? "Switched off in settings" : `${reach[k]} ${k === "in_app" ? "customers" : "opted in"}`}
                  </span></span>
              </label>
            );
          })}
        </div>
        {errors.channels && <p className="text-xs text-destructive">{errors.channels}</p>}
        <p className="text-xs text-muted-foreground">Email and SMS offers only go to customers who agreed to receive offers; every email has an unsubscribe link.</p>
      </fieldset>
      {form.channels.includes("sms") && (
        <Field id="c-dlt" label="DLT template ID for this promotional SMS" error={errors.sms_template_id}><Input id="c-dlt" value={form.sms_template_id} onChange={set("sms_template_id")} className="font-mono" /></Field>
      )}
      <div><Button type="submit" disabled={busy || !form.channels.length} data-testid="send-offer"><Send /> Review & send</Button></div>
      <ConfirmDialog open={confirming} onOpenChange={setConfirming} title="Send this offer now?"
        description={`“${form.title}” goes to ${form.channels.map((c) => `${reach[c] ?? 0} by ${CHANNEL[c].label.toLowerCase()}`).join(", ")}. This can't be undone.`}
        confirmLabel="Send offer" onConfirm={send} />
    </form>
  );
}

export function OffersTab() {
  const list = useListQuery(svc.campaigns, { pageSize: 10 });
  const columns = [
    { key: "title", header: "Offer", cell: (c) => <div className="max-w-md"><p className="font-medium">{c.title}</p><p className="line-clamp-1 text-xs text-muted-foreground">{c.body}</p></div> },
    { key: "aud", header: "Audience", cell: (c) => <span className="text-sm">{c.plan ? `${c.plan} members` : AUDIENCES.find((a) => a.value === c.audience)?.label}</span> },
    { key: "reach", header: "Sent", cell: (c) => <span className="text-xs tabular whitespace-nowrap">{c.counts.in_app} in-app · {c.counts.email} email · {c.counts.sms} SMS</span> },
    { key: "read", header: "Read in-app", cell: (c) => <span className="tabular">{c.read}</span> },
    { key: "failed", header: "Failed", cell: (c) => <span className={cn("tabular", c.delivery.failed && "text-destructive")}>{c.delivery.failed ?? 0}</span> },
    { key: "when", header: "Sent at", cell: (c) => <span className="text-sm whitespace-nowrap">{formatDateTime(c.sent_at)}</span> },
  ];
  return (
    <div className="grid gap-6">
      <NewOffer onSent={list.reload} />
      <DataTable label="Offers sent" columns={columns} list={list} searchPlaceholder="Search offers" emptyTitle="No offers sent yet" />
    </div>
  );
}

// ------------------------------------------------------------------ delivery log
export function DeliveryLogTab() {
  const list = useListQuery(svc.outbox, { filters: { status: "", channel: "" } });
  const [busy, setBusy] = useState(false);
  const sum = list.data?.summary ?? {};
  const sendNow = async () => {
    setBusy(true);
    try {
      const r = await svc.dispatch();
      toast.success(`${r.sent} sent${r.retry ? `, ${r.retry} will retry` : ""}${r.failed ? `, ${r.failed} failed` : ""}`);
      list.reload();
    } catch (e) {
      toast.error(apiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const retry = useCallback(async (o) => {
    try { await svc.retry(o.id); toast.success("Queued again"); list.reload(); } catch (e) { toast.error(apiErrorMessage(e)); }
  }, [list]);
  const columns = [
    { key: "when", header: "Created", cell: (o) => <span className="text-xs whitespace-nowrap">{formatDateTime(o.created_at)}</span> },
    { key: "ch", header: "Channel", cell: (o) => { const C = CHANNEL[o.channel]; return <span className="inline-flex items-center gap-1 text-sm"><C.Icon className="size-3.5" />{C.label}</span>; } },
    { key: "event", header: "Message", cell: (o) => <div className="max-w-sm"><p className="text-sm font-medium">{o.event_label}</p><p className="line-clamp-1 text-xs text-muted-foreground">{o.subject || o.body}</p></div> },
    { key: "to", header: "To", cell: (o) => <span className="font-mono text-xs">{o.recipient}</span> },
    { key: "status", header: "Status", cell: (o) => (
      <div><StatusBadge tone={STATUS_TONE[o.status]}>{o.status}</StatusBadge>
        {o.last_error && <p className="mt-1 max-w-48 truncate text-xs text-destructive" title={o.last_error}>{o.last_error}</p>}
        {o.status === "queued" && o.attempts > 0 && <p className="mt-1 text-xs text-muted-foreground">Attempt {o.attempts + 1} at {formatDateTime(o.next_attempt_at)}</p>}</div>
    ) },
    { key: "act", header: "", cell: (o) => (["failed", "skipped"].includes(o.status) && (
      <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); retry(o); }} aria-label={`Retry message ${o.id}`}><RotateCcw /> Retry</Button>
    )) },
  ];
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <dl className="flex flex-wrap gap-2" data-testid="outbox-summary">
          {["queued", "sent", "failed", "skipped"].map((s) => (
            <div key={s} className="rounded-lg border bg-card px-3 py-2"><dt className="text-xs text-muted-foreground capitalize">{s}</dt><dd className="font-semibold tabular">{sum[s] ?? 0}</dd></div>
          ))}
        </dl>
        <Button variant="outline" onClick={sendNow} disabled={busy} data-testid="dispatch-now">{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />} Send queued now</Button>
      </div>
      <p className="text-xs text-muted-foreground">Emails and SMS are sent by a background job every minute and retried up to 5 times. Skipped = the customer has no email/phone, or the channel was off.</p>
      <DataTable label="Delivery log" columns={columns} list={list} searchPlaceholder="Recipient, subject or event" emptyTitle="Nothing sent yet"
        filters={(
          <>
            <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
              options={[{ value: "", label: "Any status" }, ...["queued", "sent", "failed", "skipped"].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))]} />
            <FilterSelect label="Channel" value={list.filters.channel} onChange={(v) => list.setFilter("channel", v)}
              options={[{ value: "", label: "Email & SMS" }, { value: "email", label: "Email" }, { value: "sms", label: "SMS" }]} />
          </>
        )} />
    </div>
  );
}

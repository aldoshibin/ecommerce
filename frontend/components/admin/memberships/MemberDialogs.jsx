"use client";

import { useCallback, useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { FormField } from "@/components/shared/FormField";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { customerAdminService } from "@/services/admin.service";
import { COUNTER_METHODS, KIND_LABEL, MEMBERSHIP_STATUS, memberAdminService } from "@/services/membership.service";

const MONEY = { value: /^\d+(\.\d{1,2})?$/, message: "Up to 2 decimals" };
const METHOD_LABEL = Object.fromEntries([...COUNTER_METHODS, { value: "free", label: "Free" }, { value: "complimentary", label: "Complimentary" }].map((m) => [m.value, m.label]));

export function MemberStatus({ m }) {
  const s = m.status === "active" && !m.is_current ? { tone: "info", label: "Starts later" } : MEMBERSHIP_STATUS[m.status];
  return <StatusBadge tone={s.tone}>{s.label}</StatusBadge>;
}

/** Staff record a payment received at the counter; the amount must equal what's due (checked by the API too). */
function ActivateForm({ m, onDone }) {
  const { register, control, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm({
    defaultValues: { method: "cash", amount: m.amount_due, reference: "", note: "" },
  });
  const method = useWatch({ control, name: "method" });
  const submit = async (v) => {
    try {
      const d = await memberAdminService.activate(m.id, { method: v.method, amount: v.amount, reference: v.reference.trim() || null, note: v.note.trim() || null });
      toast.success(`${d.number} is now active`);
      onDone(d);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };
  return (
    <form id="activate-form" onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} noValidate className="grid gap-4 rounded-lg border p-4 sm:grid-cols-2" aria-label="Record payment">
      <p className="text-sm font-medium sm:col-span-2">Record payment received</p>
      <FormField id="act_method" label="Paid by" error={errors.method}>
        <NativeSelect id="act_method" {...register("method")}>
          {COUNTER_METHODS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
        </NativeSelect>
      </FormField>
      <FormField id="act_amount" label="Amount received (₹)" inputMode="decimal" error={errors.amount}
        {...register("amount", { required: "Required", pattern: MONEY })} />
      <FormField id="act_ref" label={method === "cheque" ? "Cheque number" : method === "upi" ? "UPI reference / UTR" : "Reference"} error={errors.reference}
        {...register("reference", { validate: (v, all) => all.method === "cash" || !!v.trim() || "Required unless paid in cash" })} />
      <FormField id="act_note" label="Note" error={errors.note} {...register("note")} />
      <Button type="submit" className="sm:col-span-2 sm:justify-self-end" disabled={isSubmitting}>
        {isSubmitting && <Loader2 className="animate-spin" />} Activate membership
      </Button>
    </form>
  );
}

function CancelForm({ m, onDone }) {
  const paid = Number(m.amount_paid) > 0;
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm({
    defaultValues: { reason: "", refund_amount: paid ? m.suggested_refund : "0", refund_method: "cash", refund_reference: "" },
  });
  const submit = async (v) => {
    const refund = paid ? v.refund_amount || "0" : "0";
    try {
      const d = await memberAdminService.cancel(m.id, {
        reason: v.reason.trim(), refund_amount: refund,
        refund_method: Number(refund) > 0 ? v.refund_method : null, refund_reference: v.refund_reference.trim() || null,
      });
      toast.success(Number(refund) > 0 ? `${d.number} cancelled · ${formatMoney(d.refund_amount)} refunded` : `${d.number} cancelled`);
      onDone(d);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };
  return (
    <form onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} noValidate className="grid gap-4 rounded-lg border border-destructive/30 p-4 sm:grid-cols-2" aria-label="Cancel membership">
      <p className="text-sm font-medium sm:col-span-2">Cancel membership</p>
      <FormField id="can_reason" label="Reason" className="sm:col-span-2" error={errors.reason} {...register("reason", { required: "Give a reason" })} />
      {paid && (
        <>
          <FormField id="can_refund" label="Refund (₹)" inputMode="decimal" error={errors.refund_amount}
            hint={`Paid ${formatMoney(m.amount_paid)}. Unused share: ${formatMoney(m.suggested_refund)}.`}
            {...register("refund_amount", { pattern: MONEY, validate: (v) => Number(v || 0) <= Number(m.amount_paid) || "More than was paid" })} />
          <FormField id="can_method" label="Refunded by" error={errors.refund_method}>
            <NativeSelect id="can_method" {...register("refund_method")}>
              {COUNTER_METHODS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="can_ref" label="Refund reference" className="sm:col-span-2" error={errors.refund_reference} {...register("refund_reference")} />
        </>
      )}
      <Button type="submit" variant="destructive" className="sm:col-span-2 sm:justify-self-end" disabled={isSubmitting}>
        {isSubmitting && <Loader2 className="animate-spin" />} Cancel membership
      </Button>
    </form>
  );
}

export function MemberDialog({ id, onClose, onChanged }) {
  const fetcher = useCallback(() => memberAdminService.get(id), [id]);
  const { data } = useApiQuery(fetcher);
  const [latest, setLatest] = useState(null);
  const [mode, setMode] = useState(null); // "cancel"
  const m = latest ?? data;
  const done = (d) => {
    setLatest(d);
    setMode(null);
    onChanged();
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        {!m ? <><DialogTitle className="sr-only">Membership</DialogTitle><Skeleton className="h-64" /></> : (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-3">{m.number} <MemberStatus m={m} /></DialogTitle>
              <DialogDescription>{m.customer.name} · {m.customer.email}{m.customer.phone && ` · ${m.customer.phone}`}</DialogDescription>
            </DialogHeader>
            <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
              <div><dt className="text-xs text-muted-foreground">Plan</dt><dd className="font-medium">{m.plan.name}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Type</dt><dd>{KIND_LABEL[m.kind]}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Starts</dt><dd>{formatDate(m.starts_at)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Ends</dt><dd>{formatDate(m.ends_at)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Plan fee</dt><dd className="tabular">{formatMoney(m.list_fee)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Credit</dt><dd className="tabular">{formatMoney(m.credit_applied)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Due</dt><dd className="font-semibold tabular">{formatMoney(m.amount_due)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">GST in fee</dt><dd className="tabular">{formatMoney(m.fee_gst)}</dd></div>
            </dl>
            {m.cancel_reason && <p className="rounded-md bg-muted px-3 py-2 text-sm">Cancelled {formatDateTime(m.cancelled_at)}: {m.cancel_reason}</p>}
            {m.transactions.length > 0 && (
              <ul className="grid gap-1 text-sm" aria-label="Payments and refunds">
                {m.transactions.map((t) => (
                  <li key={t.id} className="flex justify-between rounded-md border px-3 py-1.5">
                    <span>{t.type === "payment" ? "Payment" : "Refund"} · {METHOD_LABEL[t.method] ?? t.method}{t.reference && ` · ${t.reference}`}
                      <span className="text-xs text-muted-foreground"> · {formatDateTime(t.created_at)}</span></span>
                    <span className="tabular font-medium">{t.type === "refund" ? "− " : ""}{formatMoney(t.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
            {m.status === "pending" && mode !== "cancel" && <ActivateForm m={m} onDone={done} />}
            {mode === "cancel" && <CancelForm m={m} onDone={done} />}
            <DialogFooter>
              {["pending", "active"].includes(m.status) && mode !== "cancel" && (
                <Button variant="outline" className="text-destructive" onClick={() => setMode("cancel")}>Cancel membership…</Button>
              )}
              <Button variant="outline" onClick={onClose}>Close</Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** Give a customer a plan at no charge (loyalty, staff family, service recovery). */
export function GrantDialog({ plans, onClose, onSaved }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [customer, setCustomer] = useState(null);
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm({
    defaultValues: { plan_id: plans[0]?.id ?? "", note: "" },
  });

  useEffect(() => {
    const term = q.trim();
    let alive = true;
    const t = setTimeout(() => {
      if (term.length < 2) return alive && setResults([]);
      customerAdminService.list({ q: term, page_size: 8 }).then((d) => alive && setResults(d.items)).catch(() => {});
      return undefined;
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  const submit = async (v) => {
    if (!customer) return toast.error("Choose a customer");
    try {
      const m = await memberAdminService.grant({ user_id: customer.id, plan_id: Number(v.plan_id), note: v.note.trim() });
      toast.success(`${m.plan.name} granted to ${customer.full_name}`);
      onSaved();
      onClose();
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
    return undefined;
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Grant complimentary membership</DialogTitle>
          <DialogDescription>Starts now, nothing to pay. Recorded in the audit log with your note.</DialogDescription>
        </DialogHeader>
        <form id="grant-form" onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} noValidate className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="gr_customer">Customer</Label>
            {customer ? (
              <div className="flex items-center justify-between rounded-md border px-3 py-2 text-sm">
                <span><span className="font-medium">{customer.full_name}</span> <span className="text-muted-foreground">{customer.email}</span></span>
                <Button type="button" size="sm" variant="ghost" onClick={() => setCustomer(null)}>Change</Button>
              </div>
            ) : (
              <>
                <Input id="gr_customer" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, email or phone" autoComplete="off" />
                {results.length > 0 && (
                  <ul className="max-h-48 overflow-y-auto rounded-md border" aria-label="Matching customers">
                    {results.map((c) => (
                      <li key={c.id}>
                        <button type="button" className="w-full px-3 py-2 text-left text-sm hover:bg-muted" onClick={() => setCustomer(c)}>
                          <span className="font-medium">{c.full_name}</span> <span className="text-muted-foreground">{c.email}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
            {errors.user_id && <p className="text-sm text-destructive">{errors.user_id.message}</p>}
          </div>
          <FormField id="gr_plan" label="Plan" error={errors.plan_id}>
            <NativeSelect id="gr_plan" {...register("plan_id")}>
              {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="gr_note" label="Why" error={errors.note} {...register("note", { required: "Add a note for the audit log" })} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="grant-form" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} Grant</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

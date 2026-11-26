"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Bell, CheckCheck, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { useStore } from "@/components/store/StoreProvider";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatRelative } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { notificationService as svc } from "@/services/notification.service";

function Preferences() {
  const { data, error } = useApiQuery(svc.preferences);
  const [prefs, setPrefs] = useState(null);
  const [busy, setBusy] = useState(null);
  const current = prefs ?? data;
  const toggle = async (key, value) => {
    const next = { marketing_email: current.marketing_email, marketing_sms: current.marketing_sms, [key]: value };
    setBusy(key);
    try {
      setPrefs(await svc.setPreferences(next));
      toast.success(value ? "You'll receive offers" : "You won't receive offers");
    } catch (e) {
      toast.error(apiErrorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const row = (key, label, detail, disabled) => (
    <label htmlFor={key} className={cn("flex items-center justify-between gap-4 py-3", disabled && "opacity-60")}>
      <span><span className="text-sm font-medium">{label}</span><span className="block text-xs text-muted-foreground">{detail}</span></span>
      <span className="flex items-center gap-2">{busy === key && <Loader2 className="size-4 animate-spin" />}
        <Switch id={key} checked={!!current?.[key]} disabled={!current || busy || disabled} onCheckedChange={(v) => toggle(key, v)} /></span>
    </label>
  );
  return (
    <Card>
      <CardHeader>
        <CardTitle>Offers & promotions</CardTitle>
        <CardDescription>Messages about your orders, payments and membership are always sent. Choose whether we may also send you offers.</CardDescription>
      </CardHeader>
      <CardContent className="divide-y">
        {error ? <p className="text-sm text-destructive">{error}</p> : !current ? <Skeleton className="h-24" /> : (
          <>
            {row("marketing_email", "Offers by email", current.email)}
            {row("marketing_sms", "Offers by SMS", current.phone ? `+91 ${current.phone}` : "Add a mobile number to your account to get SMS", !current.phone)}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export default function NotificationsPage() {
  const router = useRouter();
  const { setUnread } = useStore();
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const fetcher = useCallback(() => svc.list({ page, page_size: 20, ...(filter === "unread" ? { unread: true } : {}) }), [page, filter]);
  const { data, error, reload } = useApiQuery(fetcher);
  const [marking, setMarking] = useState(false);

  const open = async (n) => {
    if (!n.read) {
      try { const r = await svc.read(n.id); setUnread(r.unread); } catch { /* still navigate */ }
    }
    if (n.link) router.push(n.link);
    else reload();
  };
  const readAll = async () => {
    setMarking(true);
    try { const r = await svc.readAll(); setUnread(r.unread); reload(); } catch (e) { toast.error(apiErrorMessage(e)); } finally { setMarking(false); }
  };
  const items = data?.items ?? [];

  return (
    <>
      <PageHeader title="Notifications" description="Updates about your orders, payments and membership, and offers from the store." />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section aria-label="Your notifications" className="grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex rounded-full border p-0.5" role="group" aria-label="Show">
              {[["all", "All"], ["unread", `Unread${data?.unread ? ` (${data.unread})` : ""}`]].map(([k, l]) => (
                <button key={k} type="button" aria-pressed={filter === k} onClick={() => { setFilter(k); setPage(1); }}
                  className={cn("rounded-full px-3.5 py-1 text-sm", filter === k ? "bg-primary text-primary-foreground" : "hover:bg-muted")}>{l}</button>
              ))}
            </div>
            <Button variant="ghost" size="sm" onClick={readAll} disabled={marking || !data?.unread} data-testid="read-all"><CheckCheck /> Mark all as read</Button>
          </div>
          {error ? <p className="text-sm text-destructive">{error}</p> : !data ? <Skeleton className="h-64 rounded-xl" /> : items.length === 0 ? (
            <EmptyState icon={Bell} title={filter === "unread" ? "You're all caught up" : "No notifications yet"}
              description="We'll let you know here when something happens with your orders or membership." />
          ) : (
            <ul className="divide-y overflow-hidden rounded-xl border bg-card" data-testid="notification-list">
              {items.map((n) => (
                <li key={n.id}>
                  <button type="button" onClick={() => open(n)} className={cn("flex w-full gap-3 px-4 py-3.5 text-left hover:bg-muted/50", !n.read && "bg-primary/[0.04]")}
                    data-testid="notification-item" data-read={n.read}>
                    <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-primary")} aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="flex items-baseline justify-between gap-3">
                        <span className={cn("text-sm", !n.read && "font-semibold")}>{n.title}</span>
                        <span className="shrink-0 text-xs text-muted-foreground">{formatRelative(n.created_at)}</span>
                      </span>
                      <span className="mt-0.5 block text-sm whitespace-pre-line text-muted-foreground">{n.body}</span>
                      {!n.read && <span className="sr-only">Unread</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {data?.pages > 1 && (
            <div className="flex items-center justify-between text-sm">
              <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
              <span className="text-muted-foreground">Page {page} of {data.pages}</span>
              <Button variant="outline" size="sm" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}>Older</Button>
            </div>
          )}
        </section>
        <div className="grid gap-4">
          <Preferences />
          <p className="text-xs text-muted-foreground">Every offer email also has an unsubscribe link. Questions? <Link href="/pages/contact" className="text-primary hover:underline">Contact us</Link>.</p>
        </div>
      </div>
    </>
  );
}

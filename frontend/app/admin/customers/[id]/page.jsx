"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Mail, MapPin, Phone, Power } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, formatDateTime } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { customerAdminService } from "@/services/admin.service";

function CustomerDetail() {
  const { id } = useParams();
  const fetcher = useCallback(() => customerAdminService.get(id), [id]);
  const { data: c, error, reload } = useApiQuery(fetcher);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [reason, setReason] = useState("");

  const toggle = async () => {
    try {
      await customerAdminService.setStatus(c.id, !c.is_active, reason || null);
      toast.success(c.is_active ? "Customer deactivated and signed out" : "Customer reactivated");
      setReason("");
      reload();
    } catch (err) {
      toast.error(apiErrorMessage(err));
      throw err;
    }
  };

  const back = (
    <Button asChild variant="ghost" size="sm" className="mb-4 -ml-2">
      <Link href="/admin/customers">
        <ArrowLeft /> Customers
      </Link>
    </Button>
  );

  if (error)
    return (
      <>
        {back}
        <EmptyState title="Customer not found" description={error} />
      </>
    );
  if (!c)
    return (
      <>
        {back}
        <Skeleton className="mb-6 h-10 w-64" />
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      </>
    );

  return (
    <>
      {back}
      <PageHeader
        title={c.full_name}
        description={`Customer since ${formatDate(c.created_at)}`}
        actions={
          <Button variant={c.is_active ? "outline" : "default"} onClick={() => setConfirmOpen(true)}>
            <Power /> {c.is_active ? "Deactivate" : "Reactivate"}
          </Button>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              Profile <ActiveBadge active={c.is_active} />
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            <p className="flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]">
              <Mail className="size-4 text-muted-foreground" /> {c.email}
              {c.is_email_verified ? <Badge variant="secondary">Verified</Badge> : <Badge variant="outline">Unverified</Badge>}
            </p>
            <p className="flex items-center gap-2">
              <Phone className="size-4 text-muted-foreground" /> {c.phone ? `+91 ${c.phone}` : "No mobile number"}
            </p>
            <dl className="mt-2 grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-muted-foreground">Last sign-in</dt>
              <dd>{formatDateTime(c.last_login_at)}</dd>
              <dt className="text-muted-foreground">GSTIN</dt>
              <dd>{c.gstin || "—"}</dd>
              <dt className="text-muted-foreground">Orders</dt>
              <dd><Link href={`/admin/orders?customer=${c.id}`} className="text-primary hover:underline">View orders</Link></dd>
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Addresses</CardTitle>
            <CardDescription>{c.addresses.length} saved</CardDescription>
          </CardHeader>
          <CardContent>
            {c.addresses.length === 0 ? (
              <p className="text-sm text-muted-foreground">No saved addresses.</p>
            ) : (
              <ul className="grid gap-3 sm:grid-cols-2">
                {c.addresses.map((a) => (
                  <li key={a.id} className="rounded-lg border p-3 text-sm">
                    <p className="mb-1 flex items-center gap-2 font-medium">
                      <MapPin className="size-3.5 text-muted-foreground" /> {a.label || "Address"}
                      {a.is_default && <Badge variant="accent">Default</Badge>}
                    </p>
                    <p className="text-muted-foreground">{[a.line1, a.line2, a.landmark].filter(Boolean).join(", ")}</p>
                    <p className="text-muted-foreground">
                      {a.city}, {a.state} – {a.pincode}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        destructive={c.is_active}
        title={c.is_active ? `Deactivate ${c.full_name}?` : `Reactivate ${c.full_name}?`}
        description={c.is_active ? "They'll be signed out everywhere and can't sign in or place orders." : "They'll be able to sign in and shop again."}
        confirmLabel={c.is_active ? "Deactivate" : "Reactivate"}
        onConfirm={toggle}
      >
        <div className="grid gap-2">
          <Label htmlFor="reason">Reason (kept in the audit log)</Label>
          <Textarea id="reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={255} placeholder="Optional" />
        </div>
      </ConfirmDialog>
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="customers.manage">
      <CustomerDetail />
    </RequirePermission>
  );
}

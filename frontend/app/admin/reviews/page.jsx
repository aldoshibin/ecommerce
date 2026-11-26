"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { Stars } from "@/components/store/ProductCard";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { contentAdminService } from "@/services/store.service";

const STATUS = { pending: ["warning", "Waiting"], approved: ["success", "Published"], rejected: ["danger", "Rejected"] };

function ReviewsPage() {
  const list = useListQuery(contentAdminService.reviews, { filters: { status: "pending", rating: "" } });
  const [rejecting, setRejecting] = useState(null);
  const [reason, setReason] = useState("");
  const [deleting, setDeleting] = useState(null);
  const act = async (r, action, why) => {
    try {
      await contentAdminService.moderate(r.id, { action, reason: why });
      toast.success(action === "approve" ? "Review published" : action === "reject" ? "Review rejected" : "Review deleted");
      list.reload();
    } catch (err) {
      toast.error(apiErrorMessage(err));
      throw err;
    }
  };
  const columns = [
    { key: "review", header: "Review", cell: (r) => (
      <div className="grid max-w-xl gap-1 whitespace-normal">
        <span className="flex flex-wrap items-center gap-2"><Stars value={r.rating} />{r.title && <span className="font-medium">{r.title}</span>}</span>
        {r.body && <span className="text-sm text-muted-foreground">{r.body}</span>}
        {r.reject_reason && <span className="text-xs text-destructive">Rejected: {r.reject_reason}</span>}
      </div>
    ) },
    { key: "product", header: "Product", cell: (r) => <Link href={`/product/${r.product.slug}`} target="_blank" className="text-sm hover:underline">{r.product.name}</Link> },
    { key: "customer", header: "Customer", cell: (r) => <div className="text-sm"><p>{r.customer?.name}</p><p className="text-xs text-muted-foreground">{formatDateTime(r.created_at)}</p></div> },
    { key: "status", header: "Status", cell: (r) => <StatusBadge tone={STATUS[r.status][0]}>{STATUS[r.status][1]}</StatusBadge> },
    { key: "actions", header: <span className="sr-only">Actions</span>, cell: (r) => (
      <div className="flex justify-end gap-1">
        {r.status !== "approved" && <Button size="sm" variant="outline" onClick={() => act(r, "approve").catch(() => {})}><Check /> Publish</Button>}
        {r.status !== "rejected" && <Button size="sm" variant="outline" onClick={() => { setReason(""); setRejecting(r); }}><X /> Reject</Button>}
        <Button size="icon" variant="ghost" aria-label="Delete review" onClick={() => setDeleting(r)}><Trash2 /></Button>
      </div>
    ) },
  ];
  return (
    <>
      <PageHeader title="Reviews" description={list.data ? `${list.data.pending} waiting for a decision. Published reviews update the product rating straight away.` : "Customer reviews of products."} />
      <DataTable label="Reviews" columns={columns} list={list} searchPlaceholder="Search product, customer or text" emptyTitle="No reviews here"
        filters={<>
          <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
            options={[{ value: "", label: "Any status" }, { value: "pending", label: "Waiting" }, { value: "approved", label: "Published" }, { value: "rejected", label: "Rejected" }]} />
          <FilterSelect label="Rating" value={list.filters.rating} onChange={(v) => list.setFilter("rating", v)}
            options={[{ value: "", label: "Any rating" }, ...[5, 4, 3, 2, 1].map((n) => ({ value: String(n), label: `${n} star${n > 1 ? "s" : ""}` }))]} />
        </>} />
      <ConfirmDialog open={!!rejecting} onOpenChange={(o) => !o && setRejecting(null)} title="Reject this review?" confirmLabel="Reject"
        description="The customer sees your reason and can edit the review and send it again."
        onConfirm={() => {
          if (!reason.trim()) { toast.error("Give a reason"); return Promise.reject(new Error("reason")); }
          return act(rejecting, "reject", reason.trim());
        }}>
        <div className="grid gap-1.5">
          <Label htmlFor="rj_reason">Reason</Label>
          <Input id="rj_reason" value={reason} maxLength={255} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Please keep reviews about the product" />
        </div>
      </ConfirmDialog>
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} destructive title="Delete this review?" confirmLabel="Delete"
        description="It's removed for good and the product rating is recalculated." onConfirm={() => act(deleting, "delete")} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="content.manage">
      <ReviewsPage />
    </RequirePermission>
  );
}

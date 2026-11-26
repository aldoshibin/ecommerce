"use client";

import Link from "next/link";
import { FileText } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime } from "@/lib/format";
import { contentAdminService } from "@/services/store.service";

function PagesList() {
  const { data, error } = useApiQuery(contentAdminService.pages);
  return (
    <>
      <PageHeader title="Website pages" description="About, contact and policy pages linked from the website footer." />
      {error ? <EmptyState title="Couldn't load pages" description={error} /> : !data ? <Skeleton className="h-64" /> : (
        <ul className="grid divide-y rounded-xl border bg-card" aria-label="Website pages">
          {data.map((p) => (
            <li key={p.slug}>
              <Link href={`/admin/pages/${p.slug}`} className="flex items-center justify-between gap-4 px-5 py-4 hover:bg-muted/50">
                <span className="flex items-center gap-3"><FileText className="size-5 text-muted-foreground" />
                  <span><span className="block font-medium">{p.title}</span><span className="text-xs text-muted-foreground">/pages/{p.slug}</span></span></span>
                <span className="flex items-center gap-3 text-xs text-muted-foreground">
                  {p.updated_at && `Updated ${formatDateTime(p.updated_at)}`}
                  <StatusBadge tone={p.is_published ? "success" : "muted"}>{p.is_published ? "Published" : "Hidden"}</StatusBadge>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="content.manage">
      <PagesList />
    </RequirePermission>
  );
}

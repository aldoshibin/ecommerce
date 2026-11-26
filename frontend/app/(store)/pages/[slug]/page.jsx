"use client";

import { useCallback } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Skeleton } from "@/components/ui/skeleton";
import { Markdown } from "@/components/store/Markdown";
import { EmptyState } from "@/components/shared/EmptyState";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate } from "@/lib/format";
import { storeService } from "@/services/store.service";

export default function InfoPage() {
  const { slug } = useParams();
  const fetcher = useCallback(() => storeService.page(slug), [slug]);
  const { data, error } = useApiQuery(fetcher);
  return (
    <article className="mx-auto max-w-3xl px-6 py-12">
      {error ? <EmptyState title="Page not found" description="It may have moved." action={<Link className="text-primary underline" href="/">Go to the homepage</Link>} />
        : !data ? <div className="grid gap-3"><Skeleton className="h-9 w-1/2" /><Skeleton className="h-40" /></div>
        : (
          <>
            <h1 className="text-3xl font-semibold tracking-tight">{data.title}</h1>
            {data.updated_at && <p className="mt-1 text-sm text-muted-foreground">Last updated {formatDate(data.updated_at)}</p>}
            <div className="mt-8"><Markdown source={data.body} /></div>
          </>
        )}
    </article>
  );
}

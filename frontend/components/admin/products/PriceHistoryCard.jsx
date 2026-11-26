"use client";

import { useCallback } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDateTime, formatMoney } from "@/lib/format";
import { productService } from "@/services/catalog.service";

/** version: changes whenever the product is saved, so the history refetches. */
export function PriceHistoryCard({ productId, canViewCost, version }) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fetcher = useCallback(() => productService.priceHistory(productId), [productId, version]);
  const { data } = useApiQuery(fetcher);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Price history</CardTitle>
        <CardDescription>Every price change is kept. Past orders always keep the price they were placed at.</CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        {!data ? (
          <div className="px-6"><Skeleton className="h-24" /></div>
        ) : (
          <Table aria-label="Price history">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-6">From</TableHead>
                <TableHead>SKU</TableHead>
                <TableHead>Sale value</TableHead>
                <TableHead>MRP</TableHead>
                {canViewCost && <TableHead>Cost</TableHead>}
                <TableHead className="pr-6">By / note</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((h) => (
                <TableRow key={h.id}>
                  <TableCell className="pl-6 whitespace-nowrap">
                    {formatDateTime(h.effective_from)} {h.is_current && <StatusBadge tone="success" className="ml-1">Current</StatusBadge>}
                  </TableCell>
                  <TableCell className="font-mono text-xs">{h.sku}</TableCell>
                  <TableCell className="tabular">{formatMoney(h.sale_value)}</TableCell>
                  <TableCell className="tabular">{formatMoney(h.mrp)}</TableCell>
                  {canViewCost && <TableCell className="tabular">{formatMoney(h.purchase_cost)}</TableCell>}
                  <TableCell className="pr-6 text-xs text-muted-foreground">{[h.changed_by, h.note].filter(Boolean).join(" · ") || "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

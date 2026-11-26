"use client";

import { Fragment } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Inbox, RotateCw, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState } from "@/components/shared/EmptyState";
import { cn } from "@/lib/utils";

/**
 * Reusable server-paginated table.
 * columns: [{ key, header, cell?: (row) => node, className?, sort?: "name" }]  (sort → "name" asc / "-name" desc)
 * list: the object returned by useListQuery
 * isExpanded(row) + renderExpanded(row): optional full-width detail row under a row
 */
export function DataTable({
  columns,
  list,
  searchPlaceholder = "Search…",
  filters,
  rowKey = (r) => r.id,
  onRowClick,
  emptyTitle = "Nothing here yet",
  emptyDescription,
  emptyAction,
  label,
  isExpanded,
  renderExpanded,
}) {
  const { data, error, loading, reload, search, setSearch, hasFilters, clearFilters, setPage, sort, setSort } = list;
  const rows = data?.items ?? [];
  const firstLoad = loading && !data;

  const toggleSort = (key) => setSort(sort === key ? `-${key}` : key);

  return (
    <div className="rounded-xl border bg-card shadow-xs">
      <div className="flex flex-col gap-3 border-b p-4 lg:flex-row lg:items-center">
        <div className="relative lg:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={searchPlaceholder}
            aria-label={searchPlaceholder}
            className="pl-9"
          />
        </div>
        {filters && <div className="flex flex-1 flex-wrap items-center gap-2">{filters}</div>}
        {hasFilters && (
          <Button variant="ghost" size="sm" onClick={clearFilters} className="self-start lg:self-auto">
            <X /> Clear
          </Button>
        )}
      </div>

      {error ? (
        <div className="flex flex-col items-center gap-3 p-10 text-center text-sm" role="alert">
          <p className="text-destructive">{error}</p>
          <Button variant="outline" size="sm" onClick={reload}>
            <RotateCw /> Try again
          </Button>
        </div>
      ) : !firstLoad && rows.length === 0 ? (
        <EmptyState
          className="m-4 border-0"
          icon={Inbox}
          title={hasFilters ? "No matches" : emptyTitle}
          description={hasFilters ? "Try a different search or clear the filters." : emptyDescription}
          action={hasFilters ? <Button variant="outline" onClick={clearFilters}>Clear filters</Button> : emptyAction}
        />
      ) : (
        <div className={cn("transition-opacity", loading && !firstLoad && "opacity-60")} aria-busy={loading}>
          <Table aria-label={label}>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                {columns.map((c) => (
                  <TableHead key={c.key} className={c.className}>
                    {c.sort ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(c.sort)}
                        className="inline-flex items-center gap-1 uppercase hover:text-foreground"
                        aria-label={`Sort by ${c.header}`}
                      >
                        {c.header}
                        {sort === c.sort && <ArrowUp className="size-3" />}
                        {sort === `-${c.sort}` && <ArrowDown className="size-3" />}
                      </button>
                    ) : (
                      c.header
                    )}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {firstLoad
                ? Array.from({ length: 5 }, (_, i) => (
                    <TableRow key={i}>
                      {columns.map((c) => (
                        <TableCell key={c.key}>
                          <Skeleton className="h-4 w-full max-w-40" />
                        </TableCell>
                      ))}
                    </TableRow>
                  ))
                : rows.map((row) => {
                    const expanded = !!(isExpanded && renderExpanded && isExpanded(row));
                    return (
                      <Fragment key={rowKey(row)}>
                        <TableRow
                          onClick={onRowClick ? () => onRowClick(row) : undefined}
                          className={cn(onRowClick && "cursor-pointer", expanded && "border-b-0 bg-muted/40")}
                          aria-expanded={renderExpanded ? expanded : undefined}
                        >
                          {columns.map((c) => (
                            <TableCell key={c.key} className={c.className}>
                              {c.cell ? c.cell(row) : row[c.key]}
                            </TableCell>
                          ))}
                        </TableRow>
                        {expanded && (
                          <TableRow className="bg-muted/40 hover:bg-muted/40">
                            <TableCell colSpan={columns.length} className="pt-0 pb-4 pl-12">
                              {renderExpanded(row)}
                            </TableCell>
                          </TableRow>
                        )}
                      </Fragment>
                    );
                  })}
            </TableBody>
          </Table>
        </div>
      )}

      {data && data.total > 0 && (
        <div className="flex items-center justify-between gap-4 border-t px-4 py-3 text-sm">
          <p className="text-muted-foreground" data-testid="table-summary">
            <span className="tabular">
              {(data.page - 1) * data.page_size + 1}–{Math.min(data.page * data.page_size, data.total)}
            </span>{" "}
            of <span className="tabular">{data.total}</span>
          </p>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => setPage(data.page - 1)} disabled={data.page <= 1 || loading} aria-label="Previous page">
              <ChevronLeft />
            </Button>
            <span className="tabular text-muted-foreground">
              Page {data.page} of {data.pages}
            </span>
            <Button variant="outline" size="sm" onClick={() => setPage(data.page + 1)} disabled={data.page >= data.pages || loading} aria-label="Next page">
              <ChevronRight />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Compact select used in DataTable filter bars. */
export function FilterSelect({ value, onChange, options, label }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      aria-label={label}
      className="h-9 rounded-md border border-input bg-card px-3 text-sm shadow-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/30"
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

export function FilterDate({ value, onChange, label }) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      {label}
      <input
        type="date"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-9 rounded-md border border-input bg-card px-2 text-sm text-foreground shadow-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/30"
      />
    </label>
  );
}

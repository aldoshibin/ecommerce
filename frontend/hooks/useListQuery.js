"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useApiQuery } from "@/hooks/useApiQuery";

/**
 * State + fetching for paginated admin lists.
 *   const list = useListQuery(staffService.list, { filters: { role: "", status: "" }, sort: "-created" });
 *   list.data        → { items, total, page, page_size, pages } | null
 *   list.setSearch / setFilter / setPage / setSort / reload
 * Search is debounced; empty filter values are not sent; any filter/search change resets to page 1.
 */
export function useListQuery(fetchPage, { filters: initialFilters = {}, sort: initialSort = "", pageSize = 20 } = {}) {
  const [search, setSearchRaw] = useState("");
  const [debounced, setDebounced] = useState("");
  const [filters, setFilters] = useState(initialFilters);
  const [page, setPage] = useState(1);
  const [sort, setSortState] = useState(initialSort);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const params = useMemo(() => {
    const p = { page, page_size: pageSize };
    if (debounced) p.q = debounced;
    if (sort) p.sort = sort;
    for (const [k, v] of Object.entries(filters)) if (v !== "" && v != null) p[k] = v;
    return p;
  }, [page, pageSize, debounced, sort, filters]);

  const fetcher = useCallback(() => fetchPage(params), [fetchPage, params]);
  const query = useApiQuery(fetcher);

  const setSearch = useCallback((v) => {
    setSearchRaw(v);
    setPage(1);
  }, []);
  const setFilter = useCallback((key, value) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setPage(1);
  }, []);
  const clearFilters = useCallback(() => {
    setFilters(initialFilters);
    setSearchRaw("");
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const setSort = useCallback((s) => {
    setSortState(s);
    setPage(1);
  }, []);

  const hasFilters = !!search || Object.entries(filters).some(([k, v]) => v !== initialFilters[k]);

  return { ...query, params, search, setSearch, filters, setFilter, clearFilters, hasFilters, page, setPage, sort, setSort };
}

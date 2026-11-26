"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Loader2, Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { formatQty } from "@/lib/format";
import { cn } from "@/lib/utils";
import { inventoryService } from "@/services/purchasing.service";

/**
 * Accessible search-as-you-type picker for product variants (combobox + listbox).
 * onSelect receives the API row: { variant_id, label, sku, unit, gst_rate, available, last_cost? }
 */
export function VariantPicker({ onSelect, exclude = [], placeholder = "Search product, SKU or barcode…", label = "Add product", autoFocus }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const boxRef = useRef(null);

  useEffect(() => {
    const term = q.trim();
    let alive = true;
    const t = setTimeout(() => {
      if (!term) {
        if (alive) setResults([]);
        return;
      }
      setBusy(true);
      inventoryService
        .search(term)
        .then((rows) => alive && (setResults(rows), setActive(0)))
        .catch(() => alive && setResults([]))
        .finally(() => alive && setBusy(false));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  useEffect(() => {
    const close = (e) => boxRef.current && !boxRef.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const options = results.filter((r) => !exclude.includes(r.variant_id));
  const choose = (row) => {
    onSelect(row);
    setQ("");
    setResults([]);
    setOpen(false);
  };

  return (
    <div ref={boxRef} className="relative">
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input
        role="combobox"
        aria-label={label}
        aria-expanded={open && !!q}
        aria-controls={listId}
        aria-autocomplete="list"
        autoFocus={autoFocus}
        value={q}
        placeholder={placeholder}
        className="pl-9"
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, options.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          else if (e.key === "Enter" && options[active]) { e.preventDefault(); choose(options[active]); }
          else if (e.key === "Escape") setOpen(false);
        }}
      />
      {busy && <Loader2 className="absolute top-1/2 right-3 size-4 -translate-y-1/2 animate-spin text-muted-foreground" />}
      {open && q.trim() && (
        <ul id={listId} role="listbox" className="absolute z-30 mt-1 max-h-72 w-full overflow-auto rounded-lg border bg-popover p-1 shadow-lg">
          {options.length === 0 && !busy ? (
            <li className="px-3 py-2 text-sm text-muted-foreground">No matching products</li>
          ) : (
            options.map((r, i) => (
              <li
                key={r.variant_id}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(r)}
                onMouseEnter={() => setActive(i)}
                className={cn("flex cursor-pointer items-center justify-between gap-3 rounded-md px-3 py-2 text-sm", i === active && "bg-muted")}
              >
                <span>
                  <span className="font-medium">{r.label}</span>
                  <span className="ml-2 font-mono text-xs text-muted-foreground">{r.sku}</span>
                </span>
                <span className="text-xs whitespace-nowrap text-muted-foreground">
                  {formatQty(r.available)} {r.unit} in stock
                </span>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

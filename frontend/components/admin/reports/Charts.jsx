"use client";

import { useState } from "react";
import { formatMoney } from "@/lib/format";

/* Small dependency-free SVG charts. Values arrive from the API already calculated; they are only scaled here for drawing. */

const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
const axisMoney = (v) => `₹${compact.format(v)}`;

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((m) => m >= v);
}

/** Vertical bars over time. points: [{label, value, orders?}] */
export function BarChart({ points, height = 220, label = "Sales", testId }) {
  const [hover, setHover] = useState(null);
  const vals = points.map((p) => Number(p.value) || 0);
  const max = niceMax(Math.max(0, ...vals));
  const W = 720;
  const H = height;
  const pad = { l: 52, r: 8, t: 12, b: 26 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const bw = iw / Math.max(points.length, 1);
  const every = Math.ceil(points.length / 8);
  const active = hover != null ? points[hover] : null;
  return (
    <figure className="relative" data-testid={testId}>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`${label} chart`}>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => {
          const y = pad.t + ih * (1 - f);
          return (
            <g key={f}>
              <line x1={pad.l} x2={W - pad.r} y1={y} y2={y} className="stroke-border" strokeDasharray={f ? "3 4" : undefined} />
              <text x={pad.l - 6} y={y + 4} textAnchor="end" className="fill-muted-foreground text-[11px]">{axisMoney(max * f)}</text>
            </g>
          );
        })}
        {points.map((p, i) => {
          const h = (vals[i] / max) * ih;
          const x = pad.l + i * bw;
          return (
            <g key={`${p.label}-${i}`} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={x} y={pad.t} width={bw} height={ih} fill="transparent" />
              <rect x={x + bw * 0.18} y={pad.t + ih - h} width={Math.max(bw * 0.64, 1)} height={Math.max(h, vals[i] > 0 ? 1.5 : 0)} rx={Math.min(3, bw * 0.2)}
                className={hover === i ? "fill-primary" : "fill-primary/75"} />
              {i % every === 0 && (
                <text x={x + bw / 2} y={H - 8} textAnchor="middle" className="fill-muted-foreground text-[11px]">{p.label}</text>
              )}
            </g>
          );
        })}
      </svg>
      {active && (
        <div className="pointer-events-none absolute top-1 right-2 rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-sm">
          <p className="font-medium">{active.label}</p>
          <p className="tabular">{formatMoney(active.value)}{active.orders != null && ` · ${active.orders} order${active.orders === 1 ? "" : "s"}`}</p>
        </div>
      )}
      <figcaption className="sr-only">{points.map((p) => `${p.label}: ${formatMoney(p.value)}`).join("; ")}</figcaption>
    </figure>
  );
}

/** Ranked horizontal bars. items: [{label, value, note?}] */
export function RankBars({ items, money = true, testId, empty = "Nothing yet" }) {
  if (!items?.length) return <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>;
  const max = Math.max(...items.map((i) => Number(i.value) || 0), 0) || 1;
  return (
    <ol className="grid gap-2.5" data-testid={testId}>
      {items.map((it) => (
        <li key={it.label} className="grid gap-1">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate">{it.label}</span>
            <span className="shrink-0 tabular font-medium">{money ? formatMoney(it.value) : it.value}{it.note && <span className="ml-1.5 text-xs font-normal text-muted-foreground">{it.note}</span>}</span>
          </div>
          <div className="h-1.5 rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary/80" style={{ width: `${Math.max(((Number(it.value) || 0) / max) * 100, 1)}%` }} />
          </div>
        </li>
      ))}
    </ol>
  );
}

const STATUS_TONE = {
  pending: "bg-[oklch(0.75_0.12_80)]", confirmed: "bg-[oklch(0.62_0.12_240)]", processing: "bg-[oklch(0.58_0.13_265)]",
  packed: "bg-[oklch(0.55_0.12_290)]", shipped: "bg-[oklch(0.6_0.1_200)]", delivered: "bg-primary", cancelled: "bg-muted-foreground/50",
  returned: "bg-[oklch(0.6_0.14_30)]",
};

/** One stacked bar with a legend. items: [{status, count}] */
export function StatusBar({ items, testId }) {
  const total = items.reduce((s, i) => s + i.count, 0);
  if (!total) return <p className="py-6 text-center text-sm text-muted-foreground">No orders yet</p>;
  return (
    <div data-testid={testId}>
      <div className="flex h-3 overflow-hidden rounded-full bg-muted">
        {items.map((i) => (
          <div key={i.status} className={STATUS_TONE[i.status] || "bg-muted-foreground"} style={{ width: `${(i.count / total) * 100}%` }} title={`${i.status}: ${i.count}`} />
        ))}
      </div>
      <ul className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        {items.map((i) => (
          <li key={i.status} className="flex items-center gap-2">
            <span className={`size-2.5 rounded-full ${STATUS_TONE[i.status] || "bg-muted-foreground"}`} />
            <span className="capitalize">{i.status.replace("_", " ")}</span>
            <span className="ml-auto tabular text-muted-foreground">{i.count}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

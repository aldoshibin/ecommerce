"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { PageHeader } from "@/components/layout/DashboardShell";
import { DataTable, FilterDate, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { useListQuery } from "@/hooks/useListQuery";
import { formatDateTime } from "@/lib/format";
import { auditService } from "@/services/admin.service";

const TONE = { failed: "danger", reuse: "danger", deleted: "danger", deactivated: "warning", updated: "info", created: "success", register: "success" };
const toneFor = (action) => TONE[Object.keys(TONE).find((k) => action.includes(k))] ?? "muted";

function Changes({ log }) {
  const keys = [...new Set([...Object.keys(log.old_values ?? {}), ...Object.keys(log.new_values ?? {})])];
  return (
    <div className="grid gap-3 text-xs">
      {keys.length > 0 && (
        <table className="w-full max-w-2xl">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 pr-4 font-medium">Field</th>
              <th className="py-1 pr-4 font-medium">Before</th>
              <th className="py-1 font-medium">After</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {keys.map((k) => (
              <tr key={k} className="align-top">
                <td className="py-1 pr-4">{k}</td>
                <td className="py-1 pr-4 break-all text-destructive/80">{JSON.stringify(log.old_values?.[k] ?? null)}</td>
                <td className="py-1 break-all text-[oklch(0.42_0.12_155)]">{JSON.stringify(log.new_values?.[k] ?? null)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="text-muted-foreground">
        {log.entity_type && (
          <>
            Target: {log.entity_type} #{log.entity_id} ·{" "}
          </>
        )}
        IP {log.ip_address || "—"} · {log.user_agent || "unknown device"}
      </p>
    </div>
  );
}

function AuditPage() {
  const list = useListQuery(auditService.list, { filters: { action: "", date_from: "", date_to: "" } });
  const { data: actions } = useApiQuery(auditService.actions);
  const [open, setOpen] = useState(() => new Set());
  const toggle = (id) =>
    setOpen((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const modules = [...new Set((actions ?? []).map((a) => a.split(".")[0]))];
  const columns = [
    {
      key: "expand",
      header: <span className="sr-only">Details</span>,
      className: "w-8",
      cell: (l) =>
        open.has(l.id) ? <ChevronDown className="size-4 text-muted-foreground" /> : <ChevronRight className="size-4 text-muted-foreground" />,
    },
    { key: "created_at", header: "When", cell: (l) => <span className="whitespace-nowrap">{formatDateTime(l.created_at)}</span> },
    { key: "action", header: "Action", cell: (l) => <StatusBadge tone={toneFor(l.action)} dot={false}><span className="font-mono">{l.action}</span></StatusBadge> },
    {
      key: "actor",
      header: "By",
      cell: (l) =>
        l.actor_email ? (
          <div>
            <p className="font-medium">{l.actor_name}</p>
            <p className="text-xs text-muted-foreground">{l.actor_email}</p>
          </div>
        ) : (
          <span className="text-muted-foreground">System / deleted user</span>
        ),
    },
    { key: "target", header: "Target", cell: (l) => (l.entity_type ? `${l.entity_type} #${l.entity_id}` : "—") },
  ];

  return (
    <>
      <PageHeader title="Audit log" description="Every sign-in, permission, settings and account change. Read-only." />
      <DataTable
        label="Audit log"
        columns={columns}
        list={list}
        isExpanded={(row) => open.has(row.id)}
        renderExpanded={(row) => <Changes log={row} />}
        searchPlaceholder="Search by user email or IP"
        onRowClick={(row) => toggle(row.id)}
        emptyTitle="No activity recorded yet"
        filters={
          <>
            <FilterSelect
              label="Action"
              value={list.filters.action}
              onChange={(v) => list.setFilter("action", v)}
              options={[
                { value: "", label: "All actions" },
                ...modules.map((m) => ({ value: `${m}.`, label: `All ${m}` })),
                ...(actions ?? []).map((a) => ({ value: a, label: a })),
              ]}
            />
            <FilterDate label="From" value={list.filters.date_from} onChange={(v) => list.setFilter("date_from", v)} />
            <FilterDate label="to" value={list.filters.date_to} onChange={(v) => list.setFilter("date_to", v)} />
          </>
        }
      />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="audit.view">
      <AuditPage />
    </RequirePermission>
  );
}

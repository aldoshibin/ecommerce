"use client";

import { useSearchParams } from "next/navigation";

import { useState } from "react";
import { RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { useApiQuery } from "@/hooks/useApiQuery";
import { cn } from "@/lib/utils";
import { settingsService } from "@/services/admin.service";
import { SettingsForm } from "./SettingsForm";

function SettingsPage() {
  const { data, error, reload } = useApiQuery(settingsService.all);
  const [overrides, setOverrides] = useState({}); // group → latest saved version
  const sp = useSearchParams();
  const [active, setActive] = useState(sp.get("group") || "company");

  const groups = data?.map((g) => overrides[g.group] ?? g);
  const current = groups?.find((g) => g.group === active);

  return (
    <>
      <PageHeader title="Settings" description="Business configuration. Changes apply immediately and are recorded in the audit log." />
      {error ? (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-6 text-sm" role="alert">
          {error}{" "}
          <Button variant="link" onClick={reload}>
            <RotateCw /> Retry
          </Button>
        </div>
      ) : !groups ? (
        <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
          <Skeleton className="h-72" />
          <Skeleton className="h-96" />
        </div>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[220px_1fr]">
          <nav aria-label="Settings sections" className="flex gap-1 overflow-x-auto lg:sticky lg:top-24 lg:flex-col">
            {groups.map((g) => (
              <button
                key={g.group}
                type="button"
                onClick={() => setActive(g.group)}
                aria-current={g.group === active ? "page" : undefined}
                className={cn(
                  "rounded-md px-3 py-2 text-left text-sm whitespace-nowrap transition-colors",
                  g.group === active ? "bg-secondary font-medium text-secondary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                {g.label}
              </button>
            ))}
          </nav>
          <Card>
            <CardHeader>
              <CardTitle>{current.label}</CardTitle>
              <CardDescription>{current.description}</CardDescription>
            </CardHeader>
            <CardContent>
              <SettingsForm key={current.group} group={current} onSaved={(g) => setOverrides((o) => ({ ...o, [g.group]: g }))} />
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="settings.manage">
      <SettingsPage />
    </RequirePermission>
  );
}

"use client";

import { useState } from "react";
import { KeyRound, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge, StatusBadge } from "@/components/shared/StatusBadge";
import { useAuth } from "@/context/AuthContext";
import { useListQuery } from "@/hooks/useListQuery";
import { formatRelative, ROLE_LABEL } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";
import { staffService } from "@/services/admin.service";
import { roleService } from "@/services/role.service";
import { useApiQuery } from "@/hooks/useApiQuery";
import { ResetPasswordDialog, StaffFormDialog } from "./StaffDialogs";

function StaffPage() {
  const { user, isSuperAdmin } = useAuth();
  const list = useListQuery(staffService.list, { filters: { role: "", status: "" }, sort: "-created" });
  const { data: roleOptions } = useApiQuery(roleService.options);
  const [form, setForm] = useState({ open: false, staff: null });
  const [resetFor, setResetFor] = useState(null);
  const [confirm, setConfirm] = useState(null); // { kind: "toggle"|"delete", staff }

  const canManage = (s) => isSuperAdmin || s.role !== "super_admin";

  const doConfirm = async () => {
    const { kind, staff } = confirm;
    try {
      if (kind === "delete") {
        await staffService.remove(staff.id);
        toast.success(`${staff.full_name} was removed`);
      } else {
        await staffService.update(staff.id, { is_active: !staff.is_active });
        toast.success(`${staff.full_name} is now ${staff.is_active ? "inactive" : "active"}`);
      }
      list.reload();
    } catch (err) {
      toast.error(apiErrorMessage(err));
      throw err;
    }
  };

  const columns = [
    {
      key: "full_name",
      header: "Name",
      sort: "name",
      cell: (s) => (
        <div>
          <p className="flex items-center gap-2 font-medium">
            {s.full_name} {s.id === user.id && <Badge variant="outline">You</Badge>}
          </p>
          <p className="text-xs text-muted-foreground">{s.email}</p>
        </div>
      ),
    },
    {
      key: "role",
      header: "Role",
      cell: (s) => <StatusBadge tone={s.role === "super_admin" ? "warning" : "info"} dot={false}>{s.role_name || ROLE_LABEL[s.role]}</StatusBadge>,
    },
    { key: "is_active", header: "Status", cell: (s) => <ActiveBadge active={s.is_active} /> },
    { key: "last_login_at", header: "Last sign-in", sort: "last_login", cell: (s) => <span className="text-muted-foreground">{formatRelative(s.last_login_at)}</span> },
    {
      key: "actions",
      header: <span className="sr-only">Actions</span>,
      className: "text-right",
      cell: (s) => {
        const self = s.id === user.id;
        const allowed = canManage(s);
        return (
          <div className="flex justify-end gap-1">
            <Button size="icon" variant="ghost" aria-label={`Edit ${s.full_name}`} disabled={!allowed} onClick={() => setForm({ open: true, staff: s })}>
              <Pencil />
            </Button>
            <Button size="icon" variant="ghost" aria-label={`Reset password for ${s.full_name}`} disabled={!allowed} onClick={() => setResetFor(s)}>
              <KeyRound />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              aria-label={`${s.is_active ? "Deactivate" : "Activate"} ${s.full_name}`}
              disabled={self || !allowed}
              onClick={() => setConfirm({ kind: "toggle", staff: s })}
            >
              <Power />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              className="text-destructive hover:text-destructive"
              aria-label={`Delete ${s.full_name}`}
              disabled={self || !allowed}
              onClick={() => setConfirm({ kind: "delete", staff: s })}
            >
              <Trash2 />
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <>
      <PageHeader
        title="Staff"
        description="People who can sign in to this admin panel."
        actions={
          <Button onClick={() => setForm({ open: true, staff: null })}>
            <Plus /> Add staff member
          </Button>
        }
      />
      <DataTable
        label="Staff"
        columns={columns}
        list={list}
        searchPlaceholder="Search name, email or phone"
        filters={
          <>
            <FilterSelect
              label="Role"
              value={list.filters.role}
              onChange={(v) => list.setFilter("role", v)}
              options={[{ value: "", label: "All roles" }, ...(roleOptions ?? []).map((r) => ({ value: r.code, label: r.name }))]}
            />
            <FilterSelect
              label="Status"
              value={list.filters.status}
              onChange={(v) => list.setFilter("status", v)}
              options={[{ value: "", label: "Any status" }, { value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }]}
            />
          </>
        }
      />

      <StaffFormDialog
        key={form.staff?.id ?? "new"}
        open={form.open}
        onOpenChange={(open) => setForm((f) => ({ ...f, open }))}
        staff={form.staff}
        isSelf={form.staff?.id === user.id}
        canAssignSuperAdmin={isSuperAdmin}
        onSaved={list.reload}
      />
      <ResetPasswordDialog open={!!resetFor} onOpenChange={(o) => !o && setResetFor(null)} staff={resetFor} />
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
        destructive={confirm?.kind === "delete" || confirm?.staff.is_active}
        title={
          confirm?.kind === "delete"
            ? `Remove ${confirm.staff.full_name}?`
            : `${confirm?.staff.is_active ? "Deactivate" : "Activate"} ${confirm?.staff.full_name}?`
        }
        description={
          confirm?.kind === "delete"
            ? "They lose access immediately. Their past actions stay in the audit log."
            : confirm?.staff.is_active
              ? "They'll be signed out everywhere and won't be able to sign in until reactivated."
              : "They'll be able to sign in again."
        }
        confirmLabel={confirm?.kind === "delete" ? "Remove" : confirm?.staff.is_active ? "Deactivate" : "Activate"}
        onConfirm={doConfirm}
      />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="admins.manage">
      <StaffPage />
    </RequirePermission>
  );
}

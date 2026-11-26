"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { Loader2, Lock, Pencil, Plus, Trash2, Users } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { FormField } from "@/components/shared/FormField";
import { useAuth } from "@/context/AuthContext";
import { roleService } from "@/services/role.service";
import { apiErrorMessage, cn } from "@/lib/utils";
import { useApiQuery } from "@/hooks/useApiQuery";

const fetchRoles = () => Promise.all([roleService.list(), roleService.permissions()]);

/** Ready-made starting points for new roles. Every permission can still be changed after creating. */
const TEMPLATES = [
  { key: "", label: "Start empty", codes: [] },
  { key: "purchase", label: "Purchase & stock — suppliers, purchase orders, goods receipts, products, stock",
    codes: ["purchases.manage", "inventory.manage", "products.manage", "categories.manage"] },
  { key: "catalogue", label: "Catalogue — products, categories, brands, prices, stock",
    codes: ["products.manage", "categories.manage", "inventory.manage"] },
  { key: "orders", label: "Orders & shipping — orders, payments, returns, shipping, customers",
    codes: ["orders.manage", "payments.manage", "returns.manage", "shipping.manage", "customers.manage"] },
  { key: "accounts", label: "Accounts — reports with profit, purchase costs, invoices",
    codes: ["reports.view", "reports.profit", "products.view_cost"] },
];

function RoleDialog({ open, onOpenChange, role, perms, onSaved }) {
  const editing = !!role;
  const { register, handleSubmit, reset, setError, formState: { errors, isSubmitting } } = useForm();
  useEffect(() => {
    if (open) reset({ name: role?.name ?? "", description: role?.description ?? "", template: "" });
  }, [open, role, reset]);

  const submit = async (v) => {
    try {
      const known = new Set(perms.map((p) => p.code));
      const saved = editing
        ? await roleService.update(role.id, { name: v.name, description: v.description || null })
        : await roleService.create({
            name: v.name, description: v.description || null,
            permission_codes: (TEMPLATES.find((t) => t.key === v.template)?.codes ?? []).filter((c) => known.has(c)),
          });
      toast.success(editing ? "Role updated" : `Role “${saved.name}” created — choose its permissions below`);
      onOpenChange(false);
      onSaved(saved);
    } catch (e) {
      const fields = e?.response?.data?.errors;
      if (Array.isArray(fields) && fields.length) fields.forEach((f) => setError(f.field, { message: f.message }));
      else toast.error(apiErrorMessage(e));
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{editing ? "Rename role" : "New role"}</DialogTitle>
          <DialogDescription>
            {editing ? "Staff with this role keep it; only the name and description change." : "Create a role, then tick exactly what it may do."}
          </DialogDescription>
        </DialogHeader>
        <form id="role-form" onSubmit={handleSubmit(submit)} className="grid gap-4" noValidate>
          <FormField id="role_name" label="Role name" placeholder="e.g. Purchase" error={errors.name}
            {...register("name", { required: "Name is required", minLength: { value: 2, message: "Name is too short" } })} />
          <FormField id="role_description" label="Description (optional)" placeholder="e.g. Buys stock from suppliers and keeps products up to date"
            error={errors.description} {...register("description")} />
          {!editing && (
            <FormField id="role_template" label="Start from">
              <NativeSelect id="role_template" {...register("template")}>
                {TEMPLATES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
              </NativeSelect>
            </FormField>
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="role-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save" : "Create role"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function RolesPage() {
  const { isSuperAdmin } = useAuth();
  const router = useRouter();
  const { data, error, reload: load } = useApiQuery(fetchRoles, { enabled: isSuperAdmin });
  const [roles, perms] = data ?? [null, []];
  const [selectedId, setSelectedId] = useState(null);
  const [edited, setEdited] = useState(null); // null = untouched, otherwise a Set of codes
  const [saving, setSaving] = useState(false);
  const [dialog, setDialog] = useState({ open: false, role: null });
  const [deleting, setDeleting] = useState(null);

  useEffect(() => {
    if (!isSuperAdmin) router.replace("/admin");
  }, [isSuperAdmin, router]);

  const role = roles?.find((r) => r.id === selectedId) ?? roles?.find((r) => r.code === "admin") ?? null;
  const savedCodes = useMemo(() => new Set(role?.permissions.map((x) => x.code)), [role]);
  const selected = edited ?? savedCodes;
  const dirty = edited !== null;

  const byModule = useMemo(() => perms.reduce((acc, p) => ((acc[p.module] ||= []).push(p), acc), {}), [perms]);

  const pick = (r) => {
    if (dirty && r.id !== role?.id && !window.confirm("Discard unsaved permission changes?")) return;
    setSelectedId(r.id);
    setEdited(null);
  };
  const toggle = (code) => {
    const n = new Set(selected);
    if (n.has(code)) n.delete(code);
    else n.add(code);
    setEdited(n);
  };

  const save = async () => {
    setSaving(true);
    try {
      await roleService.setPermissions(role.id, [...selected]);
      toast.success(`${role.name} permissions saved — they apply to signed-in staff straight away`);
      setEdited(null);
      load();
    } catch (e) {
      toast.error(apiErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  if (error)
    return (
      <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-6 text-sm">
        {error}{" "}
        <Button variant="link" onClick={load}>Retry</Button>
      </div>
    );

  return (
    <>
      <PageHeader
        title="Roles & permissions"
        description="Create roles such as Purchase or Accounts, and choose exactly what each one can do. Give a role to staff in Staff."
        actions={
          <Button onClick={() => setDialog({ open: true, role: null })} disabled={!roles}>
            <Plus /> New role
          </Button>
        }
      />
      {!roles ? (
        <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <Skeleton className="h-72" />
          <Skeleton className="h-96" />
        </div>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <nav aria-label="Roles" className="grid gap-2">
            {roles.map((r) => (
              <button
                key={r.id}
                type="button"
                onClick={() => pick(r)}
                aria-current={r.id === role?.id ? "true" : undefined}
                className={cn(
                  "rounded-xl border bg-card p-4 text-left transition-colors hover:border-primary/50",
                  r.id === role?.id && "border-primary ring-1 ring-primary",
                )}
              >
                <span className="flex items-center gap-2 font-semibold">
                  {r.name}
                  {r.locked && <Lock className="size-3.5 text-muted-foreground" aria-label="Fixed" />}
                  {!r.is_system && <Badge variant="outline" className="ml-auto text-[10px]">Custom</Badge>}
                </span>
                <span className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
                  <span className="tabular">
                    {r.code === "super_admin" ? "All" : r.id === role?.id && dirty ? selected.size : r.permissions.length} permissions
                  </span>
                  <span className="flex items-center gap-1 tabular"><Users className="size-3" /> {r.user_count}</span>
                </span>
              </button>
            ))}
          </nav>

          {role && (
            <Card>
              <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
                <div>
                  <CardTitle className="flex items-center gap-2">{role.name}</CardTitle>
                  <CardDescription className="mt-1">
                    {role.code === "super_admin"
                      ? "Super Admin always has every permission. It can't be changed."
                      : role.code === "customer"
                        ? "Customers shop on the website. They never get admin permissions."
                        : role.description || "Tick what this role may do. Staff only see the menu items and data their role allows."}
                  </CardDescription>
                </div>
                {!role.locked && (
                  <div className="flex flex-wrap gap-2">
                    {!role.is_system && (
                      <>
                        <Button variant="outline" size="sm" onClick={() => setDialog({ open: true, role })}><Pencil /> Rename</Button>
                        <Button variant="outline" size="sm" onClick={() => setDeleting(role)}><Trash2 /> Delete</Button>
                      </>
                    )}
                    <Button size="sm" onClick={save} disabled={!dirty || saving}>
                      {saving && <Loader2 className="animate-spin" />} Save permissions
                    </Button>
                  </div>
                )}
              </CardHeader>
              {!role.locked && (
                <CardContent className="grid gap-6 md:grid-cols-2">
                  {Object.entries(byModule).map(([mod, list]) => (
                    <fieldset key={mod}>
                      <legend className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{mod}</legend>
                      <div className="grid gap-1">
                        {list.map((p) => (
                          <label key={p.code} className="flex cursor-pointer items-start gap-3 rounded-md p-2 hover:bg-muted">
                            <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]"
                              checked={selected.has(p.code)} onChange={() => toggle(p.code)} />
                            <span>
                              <span className="block text-sm font-medium">{p.description}</span>
                              <Badge variant="outline" className="mt-1 font-mono text-[10px]">{p.code}</Badge>
                            </span>
                          </label>
                        ))}
                      </div>
                    </fieldset>
                  ))}
                </CardContent>
              )}
            </Card>
          )}
        </div>
      )}

      <RoleDialog
        open={dialog.open}
        onOpenChange={(o) => setDialog((d) => ({ ...d, open: o }))}
        role={dialog.role}
        perms={perms}
        onSaved={(r) => { setSelectedId(r.id); setEdited(null); load(); }}
      />
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        destructive
        title={`Delete the ${deleting?.name} role?`}
        description={deleting?.user_count
          ? `${deleting.user_count} staff member${deleting.user_count === 1 ? "" : "s"} still ${deleting.user_count === 1 ? "has" : "have"} this role. Give them another role in Staff first.`
          : "This can't be undone. No staff member has this role."}
        confirmLabel="Delete role"
        onConfirm={async () => {
          try {
            await roleService.remove(deleting.id);
            toast.success("Role deleted");
            setSelectedId(null);
            load();
          } catch (e) {
            toast.error(apiErrorMessage(e));
            throw e;
          }
        }}
      />
    </>
  );
}

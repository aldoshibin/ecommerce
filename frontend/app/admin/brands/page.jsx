"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { Loader2, Pencil, Plus, Tag, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { DataTable, FilterSelect } from "@/components/shared/DataTable";
import { FormField } from "@/components/shared/FormField";
import { ImageUploadButton } from "@/components/shared/ImageUploadButton";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { useListQuery } from "@/hooks/useListQuery";
import { mediaUrl } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { brandService } from "@/services/catalog.service";

function BrandDialog({ brand, onClose, onSaved }) {
  const editing = !!brand?.id;
  const [logo, setLogo] = useState(brand?.logo_url);
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ values: { name: brand?.name ?? "", description: brand?.description ?? "", is_active: brand?.is_active ?? true } });

  const submit = async (v) => {
    try {
      const payload = { ...v, description: v.description || null };
      if (editing) await brandService.update(brand.id, payload);
      else await brandService.create(payload);
      toast.success(editing ? "Brand updated" : "Brand added");
      onSaved();
      onClose();
    } catch (err) {
      if (err?.response?.data?.code === "duplicate_name") setError("name", { message: err.response.data.detail });
      else if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{editing ? "Edit brand" : "Add brand"}</DialogTitle>
        </DialogHeader>
        <form id="brand-form" onSubmit={handleSubmit(submit)} className="grid gap-4" noValidate>
          <FormField id="brand_name" label="Name" error={errors.name} {...register("name", { required: "Name is required" })} />
          <FormField id="brand_desc" label="Description" error={errors.description}>
            <Textarea id="brand_desc" rows={2} {...register("description")} />
          </FormField>
          <div className="flex items-center justify-between rounded-md border px-3 py-2">
            <Label htmlFor="brand_active">Active</Label>
            <Controller control={control} name="is_active" render={({ field }) => <Switch id="brand_active" checked={field.value} onCheckedChange={field.onChange} />} />
          </div>
          {editing && (
            <ImageUploadButton id="brand_logo" label="Logo" value={logo}
              onUpload={async (f) => { const r = await brandService.uploadLogo(brand.id, f); setLogo(r.logo_url); onSaved(); }} />
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="brand-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save changes" : "Add brand"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function BrandsPage() {
  const list = useListQuery(brandService.list, { filters: { status: "" }, sort: "name" });
  const [editing, setEditing] = useState(null);
  const [toDelete, setToDelete] = useState(null);

  const columns = [
    {
      key: "name", header: "Brand", sort: "name",
      cell: (b) => (
        <div className="flex items-center gap-3">
          <div className="flex size-9 items-center justify-center overflow-hidden rounded-md border bg-muted">
            {b.logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={mediaUrl(b.logo_url)} alt="" className="size-full object-contain" />
            ) : <Tag className="size-4 text-muted-foreground" />}
          </div>
          <span className="font-medium">{b.name}</span>
        </div>
      ),
    },
    { key: "product_count", header: "Products", cell: (b) => <span className="tabular">{b.product_count}</span> },
    { key: "is_active", header: "Status", cell: (b) => <ActiveBadge active={b.is_active} /> },
    {
      key: "actions", header: <span className="sr-only">Actions</span>, className: "text-right",
      cell: (b) => (
        <div className="flex justify-end gap-1">
          <Button size="icon" variant="ghost" aria-label={`Edit ${b.name}`} onClick={() => setEditing(b)}><Pencil /></Button>
          <Button size="icon" variant="ghost" className="text-destructive hover:text-destructive" aria-label={`Delete ${b.name}`} onClick={() => setToDelete(b)}>
            <Trash2 />
          </Button>
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Brands" actions={<Button onClick={() => setEditing({})}><Plus /> Add brand</Button>} />
      <DataTable label="Brands" columns={columns} list={list} searchPlaceholder="Search brands" emptyTitle="No brands yet"
        filters={<FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)}
          options={[{ value: "", label: "Any status" }, { value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }]} />} />
      {editing && <BrandDialog key={editing.id ?? "new"} brand={editing} onClose={() => setEditing(null)} onSaved={list.reload} />}
      <ConfirmDialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)} destructive title={`Delete ${toDelete?.name}?`}
        description="Brands that still have products can't be deleted." confirmLabel="Delete"
        onConfirm={async () => {
          try { await brandService.remove(toDelete.id); toast.success("Brand deleted"); list.reload(); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="categories.manage">
      <BrandsPage />
    </RequirePermission>
  );
}

"use client";

import { useState } from "react";
import { useForm, Controller } from "react-hook-form";
import { ChevronRight, FolderTree, Loader2, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { FormField } from "@/components/shared/FormField";
import { ImageUploadButton } from "@/components/shared/ImageUploadButton";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { ActiveBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { mediaUrl } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors, cn } from "@/lib/utils";
import { categoryService, productService } from "@/services/catalog.service";

function CategoryDialog({ open, onOpenChange, category, parents, defaultParent, gstRates, onSaved }) {
  const editing = !!category?.id;
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({
    values: {
      name: category?.name ?? "",
      parent_id: String(category?.parent_id ?? defaultParent ?? ""),
      description: category?.description ?? "",
      default_gst_rate: category?.default_gst_rate ? String(Number(category.default_gst_rate)) : "",
      default_hsn: category?.default_hsn ?? "",
      sort_order: category?.sort_order ?? 0,
      is_active: category?.is_active ?? true,
    },
  });
  const [imageUrl, setImageUrl] = useState(category?.image_url);

  const submit = async (v) => {
    const payload = {
      ...v,
      parent_id: v.parent_id ? Number(v.parent_id) : null,
      default_gst_rate: v.default_gst_rate || null,
      default_hsn: v.default_hsn || null,
      description: v.description || null,
      sort_order: Number(v.sort_order) || 0,
    };
    try {
      if (editing) await categoryService.update(category.id, payload);
      else await categoryService.create(payload);
      toast.success(editing ? "Category updated" : "Category added");
      onOpenChange(false);
      onSaved();
    } catch (err) {
      if (err?.response?.data?.code === "duplicate_name") setError("name", { message: err.response.data.detail });
      else if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{editing ? "Edit category" : defaultParent ? "Add subcategory" : "Add category"}</DialogTitle>
          <DialogDescription>Default GST and HSN pre-fill new products in this category.</DialogDescription>
        </DialogHeader>
        <form id="category-form" onSubmit={handleSubmit(submit)} className="grid gap-4 sm:grid-cols-2" noValidate>
          <FormField id="cat_name" label="Name" className="sm:col-span-2" error={errors.name}
            {...register("name", { required: "Name is required", minLength: { value: 2, message: "Too short" } })} />
          <FormField id="cat_parent" label="Parent" className="sm:col-span-2" error={errors.parent_id}
            hint="Leave empty for a top-level category.">
            <NativeSelect id="cat_parent" {...register("parent_id")} disabled={editing && category.children?.length > 0}>
              <option value="">— Top level —</option>
              {parents.filter((p) => p.id !== category?.id).map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </NativeSelect>
          </FormField>
          <FormField id="cat_gst" label="Default GST rate" error={errors.default_gst_rate}>
            <NativeSelect id="cat_gst" {...register("default_gst_rate")}>
              <option value="">None</option>
              {gstRates.map((r) => <option key={r} value={r}>{r}%</option>)}
            </NativeSelect>
          </FormField>
          <FormField id="cat_hsn" label="Default HSN code" inputMode="numeric" maxLength={8} error={errors.default_hsn}
            {...register("default_hsn", { pattern: { value: /^(\d{4}|\d{6}|\d{8})$/, message: "4, 6 or 8 digits" } })} />
          <FormField id="cat_desc" label="Description" className="sm:col-span-2" error={errors.description}>
            <Textarea id="cat_desc" rows={2} {...register("description")} />
          </FormField>
          <FormField id="cat_sort" label="Display order" type="number" min={0} error={errors.sort_order} {...register("sort_order")} />
          <div className="flex items-center justify-between gap-3 self-end rounded-md border px-3 py-2">
            <Label htmlFor="cat_active">Active</Label>
            <Controller control={control} name="is_active"
              render={({ field }) => <Switch id="cat_active" checked={field.value} onCheckedChange={field.onChange} />} />
          </div>
          {editing && (
            <div className="sm:col-span-2">
              <ImageUploadButton id="cat_image" label="Image" value={imageUrl}
                onUpload={async (f) => { const r = await categoryService.uploadImage(category.id, f); setImageUrl(r.image_url); onSaved(); }} />
            </div>
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="category-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save changes" : "Add"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Row({ c, depth, onEdit, onAdd, onDelete, expanded, toggle }) {
  return (
    <li>
      <div className={cn("flex items-center gap-3 border-b px-4 py-3 hover:bg-muted/40", depth && "pl-12")}>
        {!depth ? (
          <button type="button" onClick={toggle} aria-label={expanded ? `Collapse ${c.name}` : `Expand ${c.name}`}
            className={cn("rounded p-0.5 text-muted-foreground hover:bg-muted", !c.children.length && "invisible")}>
            <ChevronRight className={cn("size-4 transition-transform", expanded && "rotate-90")} />
          </button>
        ) : null}
        <div className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-md bg-secondary">
          {c.image_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={mediaUrl(c.image_url)} alt="" className="size-full object-cover" />
          ) : (
            <FolderTree className="size-4 text-primary" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{c.name}</p>
          <p className="text-xs text-muted-foreground">
            {c.product_count} product{c.product_count === 1 ? "" : "s"}
            {!depth && ` · ${c.children.length} subcategor${c.children.length === 1 ? "y" : "ies"}`}
            {c.default_gst_rate && ` · GST ${Number(c.default_gst_rate)}%`}
            {c.default_hsn && ` · HSN ${c.default_hsn}`}
          </p>
        </div>
        <ActiveBadge active={c.is_active} />
        <div className="flex gap-1">
          {!depth && (
            <Button size="sm" variant="ghost" onClick={() => onAdd(c)} aria-label={`Add subcategory to ${c.name}`}>
              <Plus /> <span className="hidden sm:inline">Sub</span>
            </Button>
          )}
          <Button size="icon" variant="ghost" onClick={() => onEdit(c)} aria-label={`Edit ${c.name}`}><Pencil /></Button>
          <Button size="icon" variant="ghost" className="text-destructive hover:text-destructive" onClick={() => onDelete(c)} aria-label={`Delete ${c.name}`}>
            <Trash2 />
          </Button>
        </div>
      </div>
    </li>
  );
}

function CategoriesPage() {
  const { data: tree, error, reload } = useApiQuery(categoryService.tree);
  const { data: options } = useApiQuery(productService.options);
  const [q, setQ] = useState("");
  const [collapsed, setCollapsed] = useState(() => new Set());
  const [dialog, setDialog] = useState(null); // { category?, parent? }
  const [toDelete, setToDelete] = useState(null);

  const term = q.trim().toLowerCase();
  const visible = (tree ?? [])
    .map((c) => ({ ...c, children: term && !c.name.toLowerCase().includes(term) ? c.children.filter((k) => k.name.toLowerCase().includes(term)) : c.children }))
    .filter((c) => !term || c.name.toLowerCase().includes(term) || c.children.length);

  const remove = async () => {
    try {
      await categoryService.remove(toDelete.id);
      toast.success(`${toDelete.name} deleted`);
      reload();
    } catch (err) {
      toast.error(apiErrorMessage(err));
      throw err;
    }
  };

  return (
    <>
      <PageHeader title="Categories" description="Two levels: categories and their subcategories."
        actions={<Button onClick={() => setDialog({})}><Plus /> Add category</Button>} />
      <div className="rounded-xl border bg-card shadow-xs">
        <div className="border-b p-4">
          <div className="relative max-w-xs">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search categories" aria-label="Search categories" className="pl-9" />
          </div>
        </div>
        {error ? (
          <p className="p-6 text-sm text-destructive">{error} <Button variant="link" onClick={reload}>Retry</Button></p>
        ) : !tree ? (
          <div className="grid gap-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
        ) : visible.length === 0 ? (
          <EmptyState className="m-4 border-0" icon={FolderTree} title={term ? "No matches" : "No categories yet"}
            description={term ? undefined : "Create categories like Dairy or Snacks, then add subcategories under them."}
            action={!term && <Button onClick={() => setDialog({})}><Plus /> Add category</Button>} />
        ) : (
          <ul aria-label="Category tree">
            {visible.map((c) => {
              const expanded = !!term || !collapsed.has(c.id);
              return (
                <li key={c.id}>
                  <ul>
                    <Row c={c} depth={0} expanded={expanded}
                      toggle={() => setCollapsed((s) => { const n = new Set(s); if (n.has(c.id)) n.delete(c.id); else n.add(c.id); return n; })}
                      onEdit={(cat) => setDialog({ category: cat })} onAdd={(p) => setDialog({ parent: p.id })} onDelete={setToDelete} />
                    {expanded && c.children.map((k) => (
                      <Row key={k.id} c={k} depth={1} onEdit={(cat) => setDialog({ category: cat })} onDelete={setToDelete} />
                    ))}
                  </ul>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {dialog && (
        <CategoryDialog key={dialog.category?.id ?? `new-${dialog.parent ?? "top"}`} open onOpenChange={(o) => !o && setDialog(null)}
          category={dialog.category} defaultParent={dialog.parent} parents={tree ?? []} gstRates={options?.gst_rates ?? []} onSaved={reload} />
      )}
      <ConfirmDialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)} destructive
        title={`Delete ${toDelete?.name}?`}
        description="Categories that still have products or subcategories can't be deleted."
        confirmLabel="Delete" onConfirm={remove} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="categories.manage">
      <CategoriesPage />
    </RequirePermission>
  );
}

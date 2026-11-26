"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { GalleryHorizontal, ImageOff, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { PageHeader } from "@/components/layout/DashboardShell";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EmptyState } from "@/components/shared/EmptyState";
import { FormField } from "@/components/shared/FormField";
import { ImageUploadButton } from "@/components/shared/ImageUploadButton";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { useApiQuery } from "@/hooks/useApiQuery";
import { formatDate, mediaUrl } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { contentAdminService } from "@/services/store.service";

function BannerDialog({ banner, onClose, onSaved }) {
  const [current, setCurrent] = useState(banner);
  const { register, control, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm({
    defaultValues: {
      title: banner?.title ?? "", subtitle: banner?.subtitle ?? "", link_url: banner?.link_url ?? "", cta_label: banner?.cta_label ?? "",
      placement: banner?.placement ?? "hero", theme: banner?.theme ?? "light", sort_order: banner?.sort_order ?? 0,
      is_active: banner?.is_active ?? true, starts_on: banner?.starts_on ?? "", ends_on: banner?.ends_on ?? "",
    },
  });
  const submit = async (v) => {
    const payload = { ...v, sort_order: Number(v.sort_order) || 0, starts_on: v.starts_on || null, ends_on: v.ends_on || null,
      subtitle: v.subtitle || null, link_url: v.link_url || null, cta_label: v.cta_label || null };
    try {
      const saved = current ? await contentAdminService.updateBanner(current.id, payload) : await contentAdminService.createBanner(payload);
      toast.success(current ? "Banner saved" : "Banner created — add an image now");
      setCurrent(saved);
      onSaved();
      if (current) onClose();
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{current ? "Edit banner" : "New banner"}</DialogTitle>
          <DialogDescription>Hero banners rotate at the top of the homepage; strip banners show as smaller offers below it.</DialogDescription>
        </DialogHeader>
        <form id="banner-form" onSubmit={(e) => { e.stopPropagation(); handleSubmit(submit)(e); }} noValidate className="grid gap-4 sm:grid-cols-2">
          <FormField id="bn_title" label="Title" className="sm:col-span-2" error={errors.title} {...register("title", { required: "Enter a title", maxLength: { value: 120, message: "Too long" } })} />
          <FormField id="bn_sub" label="Subtitle" className="sm:col-span-2" error={errors.subtitle} {...register("subtitle")} />
          <FormField id="bn_link" label="Link" placeholder="/shop?sort=discount or https://…" hint="A page on this site or a full https:// address" error={errors.link_url}
            {...register("link_url", { validate: (v) => !v || (v.startsWith("/") && !v.startsWith("//")) || v.toLowerCase().startsWith("https://") || "Use /path or https://" })} />
          <FormField id="bn_cta" label="Button text" placeholder="Shop now" error={errors.cta_label} {...register("cta_label")} />
          <FormField id="bn_place" label="Placement" error={errors.placement}>
            <NativeSelect id="bn_place" {...register("placement")}><option value="hero">Hero (top, rotating)</option><option value="strip">Strip (offer tiles)</option></NativeSelect>
          </FormField>
          <FormField id="bn_theme" label="Text colour" error={errors.theme}>
            <NativeSelect id="bn_theme" {...register("theme")}><option value="light">Dark text on a light image</option><option value="dark">White text on a dark image</option></NativeSelect>
          </FormField>
          <FormField id="bn_start" label="Show from" type="date" error={errors.starts_on} {...register("starts_on")} />
          <FormField id="bn_end" label="Show until" type="date" error={errors.ends_on}
            {...register("ends_on", { validate: (v, all) => !v || !all.starts_on || v >= all.starts_on || "On or after the start date" })} />
          <FormField id="bn_sort" label="Order" type="number" min={0} error={errors.sort_order} {...register("sort_order")} />
          <div className="flex items-center justify-between self-end rounded-md border px-3 py-2">
            <Label htmlFor="bn_active">Active</Label>
            <Controller control={control} name="is_active" render={({ field }) => <Switch id="bn_active" checked={field.value} onCheckedChange={field.onChange} />} />
          </div>
        </form>
        {current && (
          <div className="grid gap-2">
            <p className="text-sm font-medium">Image <span className="font-normal text-muted-foreground">(wide, e.g. 2400 × 800)</span></p>
            <ImageUploadButton id="bn_image" label="Banner image" value={current.image_url} maxMb={5}
              onUpload={async (file) => { const b = await contentAdminService.bannerImage(current.id, file); setCurrent(b); onSaved(); }} />
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{current && !banner ? "Done" : "Cancel"}</Button>
          <Button type="submit" form="banner-form" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} {current ? "Save banner" : "Create banner"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function BannersPage() {
  const { data, error, reload } = useApiQuery(contentAdminService.banners);
  const [editing, setEditing] = useState(undefined); // undefined = closed, null = new
  const [deleting, setDeleting] = useState(null);
  const add = <Button onClick={() => setEditing(null)}><Plus /> New banner</Button>;
  return (
    <>
      <PageHeader title="Banners" description="Offers and announcements on the homepage. Scheduled banners go live and end on their own." actions={add} />
      {error ? <EmptyState title="Couldn't load banners" description={error} />
        : !data ? <Skeleton className="h-64" />
        : !data.length ? <EmptyState icon={GalleryHorizontal} title="No banners yet" description="Without banners the homepage shows the headline from Settings → Storefront." action={add} />
        : (
          <ul className="grid gap-4 md:grid-cols-2" aria-label="Banners">
            {data.map((b) => (
              <li key={b.id} className="overflow-hidden rounded-xl border bg-card shadow-xs">
                <div className="relative aspect-[3/1] bg-muted">
                  {b.image_url
                    // eslint-disable-next-line @next/next/no-img-element
                    ? <img src={mediaUrl(b.image_url)} alt="" className="size-full object-cover" />
                    : <span className="grid size-full place-items-center text-sm text-muted-foreground"><ImageOff className="mb-1 size-6" />No image</span>}
                </div>
                <div className="flex items-start justify-between gap-3 p-4">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 font-medium">{b.title}
                      <StatusBadge tone={b.live ? "success" : "muted"}>{b.live ? "Live" : b.is_active ? "Scheduled" : "Off"}</StatusBadge></p>
                    <p className="text-xs text-muted-foreground">
                      {b.placement === "hero" ? "Hero" : "Strip"} · order {b.sort_order}
                      {(b.starts_on || b.ends_on) && ` · ${b.starts_on ? formatDate(b.starts_on) : "now"} – ${b.ends_on ? formatDate(b.ends_on) : "no end"}`}
                    </p>
                    {b.link_url && <p className="truncate text-xs text-muted-foreground">→ {b.link_url}</p>}
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <Button size="icon" variant="ghost" aria-label={`Edit ${b.title}`} onClick={() => setEditing(b)}><Pencil /></Button>
                    <Button size="icon" variant="ghost" aria-label={`Delete ${b.title}`} onClick={() => setDeleting(b)}><Trash2 /></Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      {editing !== undefined && <BannerDialog banner={editing} onClose={() => setEditing(undefined)} onSaved={reload} />}
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} destructive title={`Delete “${deleting?.title}”?`} confirmLabel="Delete banner"
        onConfirm={async () => {
          try { await contentAdminService.deleteBanner(deleting.id); toast.success("Banner deleted"); reload(); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="content.manage">
      <BannersPage />
    </RequirePermission>
  );
}

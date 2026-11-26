"use client";

import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight, ImagePlus, Loader2, Star, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { mediaUrl } from "@/lib/format";
import { apiErrorMessage, cn } from "@/lib/utils";
import { productService } from "@/services/catalog.service";

export function ImagesCard({ product, maxImages, onChanged }) {
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const [toDelete, setToDelete] = useState(null);
  const images = product.images;

  const run = async (fn, ok) => {
    setBusy(true);
    try {
      onChanged(await fn());
      if (ok) toast.success(ok);
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const upload = (files) => {
    const list = Array.from(files ?? []);
    if (!list.length) return;
    const tooBig = list.find((f) => f.size > 5 * 1024 * 1024);
    if (tooBig) return toast.error(`${tooBig.name} is larger than 5 MB`);
    run(() => productService.uploadImages(product.id, list), `${list.length} image${list.length > 1 ? "s" : ""} uploaded`)
      .finally(() => { if (input.current) input.current.value = ""; });
  };

  const move = (idx, dir) => {
    const ids = images.map((i) => i.id);
    [ids[idx], ids[idx + dir]] = [ids[idx + dir], ids[idx]];
    run(() => productService.reorderImages(product.id, ids));
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="grid gap-1.5">
          <CardTitle>Images</CardTitle>
          <CardDescription>{images.length} of {maxImages} · PNG, JPG or WebP up to 5 MB. Converted to WebP; location data is removed.</CardDescription>
        </div>
        <input ref={input} id="product-images-input" type="file" multiple accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={(e) => upload(e.target.files)} />
        <Button type="button" variant="outline" size="sm" disabled={busy || images.length >= maxImages} onClick={() => input.current?.click()}>
          {busy ? <Loader2 className="animate-spin" /> : <ImagePlus />} Upload
        </Button>
      </CardHeader>
      <CardContent>
        {images.length === 0 ? (
          <button type="button" onClick={() => input.current?.click()}
            className="flex w-full flex-col items-center gap-2 rounded-lg border border-dashed py-10 text-sm text-muted-foreground hover:bg-muted/40"
            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files); }}>
            <ImagePlus className="size-6" /> Drop images here or click to upload
          </button>
        ) : (
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4" data-testid="image-grid">
            {images.map((img, i) => (
              <li key={img.id} className={cn("group overflow-hidden rounded-lg border bg-card", img.is_primary && "ring-2 ring-primary")}>
                <div className="relative aspect-square bg-muted">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={mediaUrl(img.thumb_url)} alt={img.alt_text || ""} className="size-full object-cover" />
                  {img.is_primary && <span className="absolute top-2 left-2 rounded bg-primary px-1.5 py-0.5 text-[10px] font-medium text-primary-foreground">Main</span>}
                </div>
                <div className="grid gap-2 p-2">
                  <Input defaultValue={img.alt_text ?? ""} aria-label={`Alt text for image ${i + 1}`} className="h-8 text-xs" placeholder="Alt text"
                    onBlur={(e) => e.target.value !== (img.alt_text ?? "") && run(() => productService.updateImage(product.id, img.id, { alt_text: e.target.value }), "Alt text saved")} />
                  <div className="flex justify-between">
                    <div className="flex">
                      <Button type="button" size="icon" variant="ghost" className="size-7" disabled={busy || i === 0} onClick={() => move(i, -1)} aria-label={`Move image ${i + 1} left`}><ArrowLeft /></Button>
                      <Button type="button" size="icon" variant="ghost" className="size-7" disabled={busy || i === images.length - 1} onClick={() => move(i, 1)} aria-label={`Move image ${i + 1} right`}><ArrowRight /></Button>
                    </div>
                    <div className="flex">
                      <Button type="button" size="icon" variant="ghost" className="size-7" disabled={busy || img.is_primary} aria-label={`Make image ${i + 1} the main image`}
                        onClick={() => run(() => productService.updateImage(product.id, img.id, { is_primary: true }), "Main image updated")}><Star /></Button>
                      <Button type="button" size="icon" variant="ghost" className="size-7 text-destructive hover:text-destructive" disabled={busy}
                        aria-label={`Delete image ${i + 1}`} onClick={() => setToDelete(img)}><Trash2 /></Button>
                    </div>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      <ConfirmDialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)} destructive title="Delete this image?" confirmLabel="Delete"
        onConfirm={async () => {
          try { onChanged(await productService.removeImage(product.id, toDelete.id)); toast.success("Image deleted"); }
          catch (err) { toast.error(apiErrorMessage(err)); throw err; }
        }} />
    </Card>
  );
}

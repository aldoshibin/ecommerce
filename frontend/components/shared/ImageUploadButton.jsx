"use client";

import { useRef, useState } from "react";
import { ImageUp, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { mediaUrl } from "@/lib/format";
import { apiErrorMessage } from "@/lib/utils";

/** Square preview + upload button for a single image (category image, brand logo). */
export function ImageUploadButton({ value, onUpload, label = "Image", maxMb = 5, id = "image-upload" }) {
  const ref = useRef(null);
  const [busy, setBusy] = useState(false);

  const pick = async (file) => {
    if (!file) return;
    if (file.size > maxMb * 1024 * 1024) return toast.error(`Image must be ${maxMb} MB or smaller`);
    setBusy(true);
    try {
      await onUpload(file);
      toast.success(`${label} updated`);
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
      if (ref.current) ref.current.value = "";
    }
  };

  return (
    <div className="flex items-center gap-4">
      <div className="flex size-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border bg-muted">
        {value ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(value)} alt={label} className="size-full object-cover" />
        ) : (
          <ImageUp className="size-5 text-muted-foreground" />
        )}
      </div>
      <input ref={ref} id={id} type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
      <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => ref.current?.click()}>
        {busy ? <Loader2 className="animate-spin" /> : <ImageUp />} {value ? `Replace ${label.toLowerCase()}` : `Upload ${label.toLowerCase()}`}
      </Button>
    </div>
  );
}

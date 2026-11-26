"use client";

import { useCallback } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Controller, useForm, useWatch } from "react-hook-form";
import { ArrowLeft, ExternalLink, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { FormField } from "@/components/shared/FormField";
import { RequirePermission } from "@/components/shared/RequirePermission";
import { Markdown } from "@/components/store/Markdown";
import { useApiQuery } from "@/hooks/useApiQuery";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { contentAdminService } from "@/services/store.service";

function Editor({ page }) {
  const { register, control, handleSubmit, setError, reset, formState: { errors, isSubmitting, isDirty } } = useForm({
    defaultValues: { title: page.title, body: page.body, is_published: page.is_published },
  });
  const body = useWatch({ control, name: "body" });
  const submit = async (v) => {
    try {
      const saved = await contentAdminService.savePage(page.slug, v);
      reset({ title: saved.title, body: saved.body, is_published: saved.is_published });
      toast.success("Page saved");
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };
  return (
    <form onSubmit={handleSubmit(submit)} noValidate className="grid gap-6 xl:grid-cols-2" aria-label="Page editor">
      <Card>
        <CardHeader><CardTitle>Content</CardTitle></CardHeader>
        <CardContent className="grid gap-4">
          <FormField id="pg_title" label="Title" error={errors.title} {...register("title", { required: "Enter a title" })} />
          <FormField id="pg_body" label="Text" error={errors.body}
            hint="# Heading · - list item · **bold** · _italic_ · [link text](/shop). A blank line starts a new paragraph.">
            <Textarea id="pg_body" rows={18} className="font-mono text-sm" {...register("body", { maxLength: { value: 50000, message: "Too long" } })} />
          </FormField>
          <div className="flex items-center justify-between rounded-md border px-3 py-2">
            <Label htmlFor="pg_pub">Published (visible on the website)</Label>
            <Controller control={control} name="is_published" render={({ field }) => <Switch id="pg_pub" checked={field.value} onCheckedChange={field.onChange} />} />
          </div>
          <Button type="submit" className="justify-self-end" disabled={isSubmitting || !isDirty}>{isSubmitting && <Loader2 className="animate-spin" />} Save page</Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Preview</CardTitle></CardHeader>
        <CardContent><Markdown source={body} /></CardContent>
      </Card>
    </form>
  );
}

function EditPage() {
  const { slug } = useParams();
  const fetcher = useCallback(() => contentAdminService.page(slug), [slug]);
  const { data, error } = useApiQuery(fetcher);
  if (error) return <EmptyState title="Page not found" description={error} />;
  if (!data) return <Skeleton className="h-96" />;
  return (
    <>
      <PageHeader title={data.title} description={`/pages/${data.slug}`}
        actions={<>
          <Button asChild variant="outline"><a href={`/pages/${data.slug}`} target="_blank" rel="noreferrer"><ExternalLink /> View</a></Button>
          <Button asChild variant="outline"><Link href="/admin/pages"><ArrowLeft /> All pages</Link></Button>
        </>} />
      <Editor page={data} />
    </>
  );
}

export default function Page() {
  return (
    <RequirePermission permission="content.manage">
      <EditPage />
    </RequirePermission>
  );
}

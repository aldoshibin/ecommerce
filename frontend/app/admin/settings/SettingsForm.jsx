"use client";

import { useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { ImageUp, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { INDIAN_STATES } from "@/lib/indian-states";
import { mediaUrl } from "@/lib/format";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { settingsService } from "@/services/admin.service";

const LIST_TYPES = ["decimal_list", "string_list"];
const toFormValue = (s) => (s.type === "bool" ? !!s.value : LIST_TYPES.includes(s.type) ? (s.value ?? []).join(", ") : s.value ?? "");

/** Renders one settings group from the metadata returned by the API. */
export function SettingsForm({ group, onSaved }) {
  const fields = group.settings.filter((s) => s.type !== "image");
  const image = group.settings.find((s) => s.type === "image");
  const defaults = Object.fromEntries(fields.map((s) => [s.key, toFormValue(s)]));
  const {
    register,
    control,
    handleSubmit,
    setError,
    reset,
    formState: { errors, isSubmitting, isDirty, dirtyFields },
  } = useForm({ values: defaults });

  const submit = async (values) => {
    // send only what changed; numbers go as entered and the API validates/normalises them
    const changed = Object.fromEntries(Object.keys(dirtyFields).map((k) => [k, values[k]]));
    try {
      const updated = await settingsService.updateGroup(group.group, changed);
      toast.success(`${group.label} saved`);
      onSaved(updated);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <div className="grid gap-8">
      {image && <LogoField setting={image} onChange={(value) => onSaved({ ...group, settings: group.settings.map((s) => (s.key === image.key ? { ...s, value } : s)) })} />}
      <form onSubmit={handleSubmit(submit)} className="grid gap-6" noValidate aria-label={group.label}>
        {fields.map((s) => (
          <Field key={s.key} s={s} register={register} control={control} error={errors[s.key]} />
        ))}
        <div className="flex gap-2 border-t pt-6">
          <Button type="submit" disabled={!isDirty || isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} Save {group.label.toLowerCase()}
          </Button>
          {isDirty && (
            <Button type="button" variant="ghost" onClick={() => reset(defaults)}>
              Discard changes
            </Button>
          )}
        </div>
      </form>
    </div>
  );
}

function Field({ s, register, control, error }) {
  const id = `setting-${s.key}`;
  const describedBy = error ? `${id}-error` : s.description ? `${id}-desc` : undefined;
  const common = { id, "aria-invalid": !!error, "aria-describedby": describedBy };
  const rules = { required: s.required && `${s.label} is required` };

  if (s.type === "bool") {
    return (
      <div className="flex items-start justify-between gap-6">
        <div>
          <Label htmlFor={id}>{s.label}</Label>
          {s.description && <p id={`${id}-desc`} className="mt-1 text-xs text-muted-foreground">{s.description}</p>}
        </div>
        <Controller
          control={control}
          name={s.key}
          render={({ field }) => <Switch id={id} checked={field.value} onCheckedChange={field.onChange} aria-describedby={describedBy} />}
        />
      </div>
    );
  }

  let input;
  if (s.type === "choice") {
    input = (
      <NativeSelect {...common} {...register(s.key, rules)}>
        {s.choices.map((c) => (
          <option key={c.value} value={c.value}>
            {c.label}
          </option>
        ))}
      </NativeSelect>
    );
  } else if (s.type === "state_code") {
    input = (
      <NativeSelect {...common} {...register(s.key, rules)}>
        <option value="">Select state</option>
        {INDIAN_STATES.map((st) => (
          <option key={st.code} value={st.code}>
            {st.name} ({st.code})
          </option>
        ))}
      </NativeSelect>
    );
  } else if (LIST_TYPES.includes(s.type)) {
    input = <Input {...common} placeholder="Comma-separated" {...register(s.key, rules)} />;
  } else if (s.type === "text") {
    input = <Textarea rows={3} maxLength={s.max_length} {...common} {...register(s.key, rules)} />;
  } else if (s.type === "int" || s.type === "decimal") {
    input = (
      <Input
        type="number"
        inputMode="decimal"
        step={s.type === "int" ? 1 : 0.01}
        min={s.min ?? undefined}
        max={s.max ?? undefined}
        className="max-w-40"
        {...common}
        {...register(s.key, { ...rules, setValueAs: (v) => (v === "" ? null : s.type === "int" ? Number(v) : String(v)) })}
      />
    );
  } else {
    const upper = ["gstin", "pan"].includes(s.type);
    input = (
      <Input
        type={s.type === "email" ? "email" : s.type === "phone" ? "tel" : "text"}
        maxLength={s.type === "gstin" ? 15 : s.type === "pan" ? 10 : s.type === "pincode" ? 6 : s.max_length}
        className={upper ? "font-mono uppercase" : undefined}
        {...common}
        {...register(s.key, rules)}
      />
    );
  }

  return (
    <div className="grid gap-2">
      <Label htmlFor={id}>
        {s.label}
        {s.required && <span className="text-destructive">*</span>}
      </Label>
      {input}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs font-medium text-destructive">
          {error.message}
        </p>
      ) : (
        s.description && <p id={`${id}-desc`} className="text-xs text-muted-foreground">{s.description}</p>
      )}
    </div>
  );
}

function LogoField({ setting, onChange }) {
  const inputRef = useRef(null);
  const [busy, setBusy] = useState(false);

  const upload = async (file) => {
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) return toast.error("Logo must be 2 MB or smaller");
    setBusy(true);
    try {
      const { logo_url } = await settingsService.uploadLogo(file);
      onChange(logo_url);
      toast.success("Logo updated");
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await settingsService.removeLogo();
      onChange("");
      toast.success("Logo removed");
    } catch (err) {
      toast.error(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex items-center gap-5">
      <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-xl border bg-muted">
        {setting.value ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(setting.value)} alt="Company logo" className="size-full object-contain" data-testid="logo-preview" />
        ) : (
          <ImageUp className="size-6 text-muted-foreground" />
        )}
      </div>
      <div className="grid gap-2">
        <Label htmlFor="logo-input">{setting.label}</Label>
        <p className="text-xs text-muted-foreground">{setting.description}</p>
        <div className="flex gap-2">
          <input
            ref={inputRef}
            id="logo-input"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="sr-only"
            onChange={(e) => upload(e.target.files?.[0])}
          />
          <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => inputRef.current?.click()}>
            {busy ? <Loader2 className="animate-spin" /> : <ImageUp />} {setting.value ? "Replace" : "Upload"}
          </Button>
          {setting.value && (
            <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={remove}>
              <Trash2 /> Remove
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

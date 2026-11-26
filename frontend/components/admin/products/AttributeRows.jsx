"use client";

import { useFieldArray } from "react-hook-form";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Editable list of variant attributes (e.g. size = 1 kg, colour = Red). */
export function AttributeRows({ control, register, name, error }) {
  const { fields, append, remove } = useFieldArray({ control, name });
  return (
    <div className="grid gap-2">
      {fields.map((f, i) => (
        <div key={f.id} className="flex gap-2">
          <Input placeholder="Attribute (e.g. size)" aria-label={`Attribute ${i + 1} name`} {...register(`${name}.${i}.key`)} />
          <Input placeholder="Value (e.g. 1 kg)" aria-label={`Attribute ${i + 1} value`} {...register(`${name}.${i}.value`)} />
          <Button type="button" size="icon" variant="ghost" onClick={() => remove(i)} aria-label={`Remove attribute ${i + 1}`}>
            <X />
          </Button>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" className="w-fit" onClick={() => append({ key: "", value: "" })}>
        <Plus /> Add attribute
      </Button>
      {error && <p role="alert" className="text-xs font-medium text-destructive">{error.message}</p>}
    </div>
  );
}

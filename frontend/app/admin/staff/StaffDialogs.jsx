"use client";

import { useForm } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { NativeSelect } from "@/components/ui/native-select";
import { FormField, PasswordField } from "@/components/shared/FormField";
import { staffService } from "@/services/admin.service";
import { roleService } from "@/services/role.service";
import { useApiQuery } from "@/hooks/useApiQuery";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";

const PHONE_RE = /^(\+?91|0)?[6-9]\d{9}$/;
const PASSWORD_RULES = {
  required: "Password is required",
  minLength: { value: 8, message: "At least 8 characters" },
  validate: (v) => (/[A-Za-z]/.test(v) && /\d/.test(v)) || "Use at least one letter and one number",
};

function handleServerError(err, setError) {
  const d = err?.response?.data;
  if (d?.code === "email_taken") setError("email", { message: d.detail });
  else if (d?.code === "phone_taken") setError("phone", { message: d.detail });
  else if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
}

/** Create (staff = null) or edit a staff member. */
export function StaffFormDialog({ open, onOpenChange, staff, canAssignSuperAdmin, isSelf, onSaved }) {
  const editing = !!staff;
  const { data: roleOptions } = useApiQuery(roleService.options, { enabled: open });
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({
    shouldUnregister: true, // fields that aren't rendered (e.g. password when editing) are never validated or sent
    values: editing
      ? { full_name: staff.full_name, email: staff.email, phone: staff.phone ?? "", role: staff.role }
      : { full_name: "", email: "", phone: "", role: "admin", password: "" },
  });

  const submit = async ({ email, password, ...v }) => {
    const payload = { ...v, phone: v.phone || null };
    try {
      if (editing) {
        if (isSelf) delete payload.role;
        await staffService.update(staff.id, payload);
        toast.success("Staff member updated");
      } else {
        await staffService.create({ ...payload, email, password });
        toast.success("Staff member added. They can sign in now.");
      }
      onOpenChange(false);
      onSaved();
    } catch (err) {
      handleServerError(err, setError);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{editing ? "Edit staff member" : "Add staff member"}</DialogTitle>
          <DialogDescription>
            {editing ? "Role changes sign the person out so new access applies straight away." : "They sign in with this email and password."}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={handleSubmit(submit)} className="grid gap-4" noValidate id="staff-form">
          <FormField id="staff_full_name" label="Full name" error={errors.full_name} {...register("full_name", { required: "Name is required" })} />
          <FormField
            id="staff_email"
            label="Email"
            type="email"
            disabled={editing}
            hint={editing ? "Email can't be changed." : undefined}
            error={errors.email}
            {...register("email", { required: !editing && "Email is required", pattern: { value: /^\S+@\S+\.\S+$/, message: "Enter a valid email" } })}
          />
          <FormField
            id="staff_phone"
            label="Mobile number (optional)"
            type="tel"
            error={errors.phone}
            {...register("phone", { validate: (v) => !v || PHONE_RE.test(v.replace(/[\s-]/g, "")) || "Enter a valid 10-digit mobile number" })}
          />
          <FormField id="staff_role" label="Role" error={errors.role} hint={isSelf ? "You can't change your own role." : undefined}>
            {roleOptions ? (
              <NativeSelect id="staff_role" disabled={isSelf || (editing && staff.role === "super_admin" && !canAssignSuperAdmin)} {...register("role")}>
                {roleOptions
                  .filter((r) => r.code !== "super_admin" || canAssignSuperAdmin || staff?.role === "super_admin")
                  .map((r) => (
                    <option key={r.code} value={r.code}>
                      {r.code === "super_admin" ? "Super Admin — full access" : r.code === "admin" ? "Admin — store operations" : r.name}
                    </option>
                  ))}
              </NativeSelect>
            ) : (
              <NativeSelect id="staff_role" disabled><option>Loading roles…</option></NativeSelect>
            )}
          </FormField>
          {!editing && (
            <PasswordField id="staff_password" label="Temporary password" autoComplete="new-password" hint="Share it securely; they can change it after signing in." error={errors.password} {...register("password", PASSWORD_RULES)} />
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form="staff-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} {editing ? "Save changes" : "Add staff member"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ResetPasswordDialog({ open, onOpenChange, staff }) {
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { new_password: "" } });

  const submit = async ({ new_password }) => {
    try {
      await staffService.resetPassword(staff.id, new_password);
      toast.success(`Password reset for ${staff.full_name}. They've been signed out everywhere.`);
      reset();
      onOpenChange(false);
    } catch (err) {
      if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Reset password</DialogTitle>
          <DialogDescription>Set a new password for {staff?.full_name}. All their sessions will end.</DialogDescription>
        </DialogHeader>
        <form onSubmit={handleSubmit(submit)} id="reset-form" noValidate>
          <PasswordField id="new_password" label="New password" autoComplete="new-password" error={errors.new_password} {...register("new_password", PASSWORD_RULES)} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form="reset-form" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="animate-spin" />} Reset password
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

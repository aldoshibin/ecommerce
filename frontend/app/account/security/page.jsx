"use client";

import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { Loader2, MonitorSmartphone } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PasswordField } from "@/components/shared/FormField";
import { PageHeader } from "@/components/layout/DashboardShell";
import { useAuth } from "@/context/AuthContext";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";

export default function SecurityPage() {
  const { changePassword, logoutAll } = useAuth();
  const router = useRouter();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { current_password: "", new_password: "", confirm: "" } });

  const onSubmit = async ({ current_password, new_password }) => {
    try {
      await changePassword({ current_password, new_password });
      toast.success("Password changed. Other devices have been signed out.");
      reset();
    } catch (err) {
      const code = err?.response?.data?.code;
      if (code === "invalid_password") setError("current_password", { message: err.response.data.detail });
      else if (code === "password_reused") setError("new_password", { message: err.response.data.detail });
      else if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err));
    }
  };

  const logoutEverywhere = async () => {
    try {
      await logoutAll();
      toast.success("Signed out on all devices");
      router.replace("/login");
    } catch (err) {
      toast.error(apiErrorMessage(err));
    }
  };

  return (
    <>
      <PageHeader title="Password & security" />
      <div className="grid max-w-3xl gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Change password</CardTitle>
            <CardDescription>Changing your password signs you out everywhere else.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit(onSubmit)} className="grid max-w-sm gap-4" noValidate>
              <PasswordField
                id="current_password"
                label="Current password"
                autoComplete="current-password"
                error={errors.current_password}
                {...register("current_password", { required: "Required" })}
              />
              <PasswordField
                id="new_password"
                label="New password"
                autoComplete="new-password"
                hint="At least 8 characters, with a letter and a number."
                error={errors.new_password}
                {...register("new_password", {
                  required: "Required",
                  minLength: { value: 8, message: "At least 8 characters" },
                  validate: (v) => (/[A-Za-z]/.test(v) && /\d/.test(v)) || "Use at least one letter and one number",
                })}
              />
              <PasswordField
                id="confirm"
                label="Confirm new password"
                autoComplete="new-password"
                error={errors.confirm}
                {...register("confirm", { validate: (v, all) => v === all.new_password || "Passwords do not match" })}
              />
              <Button type="submit" disabled={isSubmitting} className="w-fit">
                {isSubmitting && <Loader2 className="animate-spin" />} Update password
              </Button>
            </form>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Active sessions</CardTitle>
            <CardDescription>Lost a phone or used a shared computer? Sign out of every device at once.</CardDescription>
          </CardHeader>
          <CardContent>
            <Button variant="outline" onClick={logoutEverywhere}>
              <MonitorSmartphone /> Sign out of all devices
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

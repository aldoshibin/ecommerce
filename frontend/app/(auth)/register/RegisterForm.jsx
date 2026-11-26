"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { FormField, PasswordField } from "@/components/shared/FormField";
import { homeFor, useAuth } from "@/context/AuthContext";
import { apiErrorMessage, applyFieldErrors } from "@/lib/utils";
import { useApiQuery } from "@/hooks/useApiQuery";
import { settingsService } from "@/services/admin.service";

export function RegisterForm() {
  const { register: signUp, status, user } = useAuth();
  const router = useRouter();
  const nextParam = useSearchParams().get("next");
  const next = nextParam && nextParam.startsWith("/") && !nextParam.startsWith("//") ? nextParam : null;
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ defaultValues: { full_name: "", email: "", phone: "", password: "", confirm: "", marketing_opt_in: false } });

  useEffect(() => {
    if (status === "authenticated") router.replace(next || homeFor(user));
  }, [status, user, next, router]);

  const { data: publicSettings } = useApiQuery(settingsService.public);
  const registration = publicSettings?.registration ?? {};
  const phoneRequired = !!registration.require_phone;

  if (registration.enabled === false) {
    return (
      <>
        <h1 className="text-2xl font-semibold tracking-tight">Sign-ups are paused</h1>
        <p className="mt-2 text-sm text-muted-foreground">We&apos;re not accepting new accounts right now. Please check back soon.</p>
        <p className="mt-8 text-sm text-muted-foreground">
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </p>
      </>
    );
  }

  const onSubmit = async ({ confirm, phone, ...values }) => {
    try {
      const u = await signUp({ ...values, phone: phone || null });
      toast.success("Account created. Welcome aboard!");
      router.replace(next || homeFor(u));
    } catch (err) {
      const code = err?.response?.data?.code;
      if (code === "email_taken") setError("email", { message: err.response.data.detail });
      else if (code === "phone_taken" || code === "phone_required") setError("phone", { message: err.response.data.detail });
      else if (!applyFieldErrors(err, setError)) toast.error(apiErrorMessage(err, "Could not create your account"));
    }
  };

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
      <p className="mt-1 text-sm text-muted-foreground">Shop faster, track orders and unlock member prices.</p>

      <form onSubmit={handleSubmit(onSubmit)} className="mt-8 grid gap-5" noValidate>
        <FormField
          id="full_name"
          label="Full name"
          autoComplete="name"
          error={errors.full_name}
          {...register("full_name", {
            required: "Name is required",
            minLength: { value: 2, message: "Name is too short" },
          })}
        />
        <FormField
          id="email"
          label="Email"
          type="email"
          autoComplete="email"
          error={errors.email}
          {...register("email", {
            required: "Email is required",
            pattern: { value: /^\S+@\S+\.\S+$/, message: "Enter a valid email" },
          })}
        />
        <FormField
          id="phone"
          label={phoneRequired ? "Mobile number" : "Mobile number (optional)"}
          type="tel"
          inputMode="numeric"
          autoComplete="tel-national"
          placeholder="98765 43210"
          error={errors.phone}
          {...register("phone", {
            required: phoneRequired && "Mobile number is required",
            validate: (v) =>
              !v || /^(\+?91|0)?[6-9]\d{9}$/.test(v.replace(/[\s-]/g, "")) || "Enter a valid 10-digit mobile number",
          })}
        />
        <PasswordField
          id="password"
          label="Password"
          autoComplete="new-password"
          hint="At least 8 characters, with a letter and a number."
          error={errors.password}
          {...register("password", {
            required: "Password is required",
            minLength: { value: 8, message: "At least 8 characters" },
            validate: (v) => (/[A-Za-z]/.test(v) && /\d/.test(v)) || "Use at least one letter and one number",
          })}
        />
        <PasswordField
          id="confirm"
          label="Confirm password"
          autoComplete="new-password"
          error={errors.confirm}
          {...register("confirm", { validate: (v, all) => v === all.password || "Passwords do not match" })}
        />
        <label htmlFor="marketing_opt_in" className="flex items-start gap-2.5 text-sm">
          <input id="marketing_opt_in" type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" {...register("marketing_opt_in")} />
          <span>Send me offers and new arrivals. <span className="text-muted-foreground">Change this any time under Notifications.</span></span>
        </label>
        <Button type="submit" size="lg" disabled={isSubmitting} className="mt-2">
          {isSubmitting && <Loader2 className="animate-spin" />}
          Create account
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-primary hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}

import { Suspense } from "react";
import { RegisterForm } from "./RegisterForm";
import { PageLoader } from "@/components/shared/PageLoader";

export const metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <RegisterForm />
    </Suspense>
  );
}

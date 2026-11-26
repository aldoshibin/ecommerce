import { Suspense } from "react";
import { LoginForm } from "./LoginForm";
import { PageLoader } from "@/components/shared/PageLoader";

export const metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <Suspense fallback={<PageLoader />}>
      <LoginForm />
    </Suspense>
  );
}

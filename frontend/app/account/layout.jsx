import { Suspense } from "react";
import { PageLoader } from "@/components/shared/PageLoader";
import { AccountLayoutClient } from "./AccountLayoutClient";

// Server layout: the Suspense boundary lets dynamic routes (e.g. /account/…/[id]) prerender a shell
// while the client shell reads the URL and session.
export default function AccountLayout({ children }) {
  return (
    <Suspense fallback={<PageLoader />}>
      <AccountLayoutClient>{children}</AccountLayoutClient>
    </Suspense>
  );
}

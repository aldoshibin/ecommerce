import { Suspense } from "react";
import { PageLoader } from "@/components/shared/PageLoader";
import { AdminLayoutClient } from "./AdminLayoutClient";

// Server layout: the Suspense boundary lets dynamic routes (e.g. /admin/…/[id]) prerender a shell
// while the client shell reads the URL and session.
export default function AdminLayout({ children }) {
  return (
    <Suspense fallback={<PageLoader />}>
      <AdminLayoutClient>{children}</AdminLayoutClient>
    </Suspense>
  );
}

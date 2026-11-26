import { Suspense } from "react";
import { PageLoader } from "@/components/shared/PageLoader";
import { StoreShell } from "@/components/store/StoreShell";

// Server layout: the Suspense boundary lets store pages that read the URL (search, filters, [slug])
// prerender a shell while the client shell loads.
export default function StoreLayout({ children }) {
  return (
    <Suspense fallback={<PageLoader />}>
      <StoreShell>{children}</StoreShell>
    </Suspense>
  );
}

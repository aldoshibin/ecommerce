import { Loader2 } from "lucide-react";

export function PageLoader({ label = "Loading…" }) {
  return (
    <div className="flex min-h-[50vh] flex-1 items-center justify-center" role="status" aria-live="polite">
      <Loader2 className="size-6 animate-spin text-primary" />
      <span className="sr-only">{label}</span>
    </div>
  );
}

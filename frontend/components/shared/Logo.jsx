import Link from "next/link";
import { cn } from "@/lib/utils";

export function Logo({ className, inverted = false, compact = false }) {
  return (
    <Link href="/" aria-label="New Supermarket home" className={cn("inline-flex items-center gap-2 font-semibold tracking-tight", className)}>
      <span
        className={cn(
          "flex size-8 items-center justify-center rounded-lg text-sm font-bold",
          inverted ? "bg-sidebar-foreground text-sidebar" : "bg-primary text-primary-foreground",
        )}
        aria-hidden
      >
        NS
      </span>
      <span className={cn("text-lg", compact && "hidden sm:inline")}>New Supermarket</span>
    </Link>
  );
}

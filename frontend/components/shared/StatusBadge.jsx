import { cn } from "@/lib/utils";

const TONES = {
  success: "bg-success/12 text-[oklch(0.42_0.12_155)] ring-success/25",
  muted: "bg-muted text-muted-foreground ring-border",
  warning: "bg-warning/15 text-[oklch(0.45_0.11_70)] ring-warning/30",
  danger: "bg-destructive/10 text-destructive ring-destructive/20",
  info: "bg-secondary text-secondary-foreground ring-primary/15",
};

export function StatusBadge({ tone = "muted", children, dot = true, className }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", TONES[tone], className)}>
      {dot && <span className="size-1.5 rounded-full bg-current" aria-hidden />}
      {children}
    </span>
  );
}

export function ActiveBadge({ active }) {
  return <StatusBadge tone={active ? "success" : "muted"}>{active ? "Active" : "Inactive"}</StatusBadge>;
}

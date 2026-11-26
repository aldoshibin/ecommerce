"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut, Menu, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Logo } from "@/components/shared/Logo";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";

const ROLE_LABEL = { super_admin: "Super Admin", admin: "Admin", customer: "Customer" };

/**
 * Reusable sidebar + top bar layout for both the admin and customer dashboards.
 * nav: [{ section, items: [{ href, label, icon, soon?, visible? }] }]
 */
export function DashboardShell({ nav, variant = "admin", headerExtra = null, children }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const dark = variant === "admin";

  const handleLogout = async () => {
    await logout();
    toast.success("You have been signed out");
    router.replace("/login");
  };

  const sidebar = (
    <nav className="flex h-full flex-col gap-6 overflow-y-auto p-4" aria-label="Dashboard">
      <div className="px-2 pt-1">
        <Logo inverted={dark} />
      </div>
      {nav.filter((group) => group.items.some((i) => i.visible !== false)).map((group) => (
        <div key={group.section}>
          <p className={cn("mb-2 px-3 text-[11px] font-semibold tracking-wider uppercase", dark ? "text-sidebar-muted" : "text-muted-foreground")}>
            {group.section}
          </p>
          <ul className="grid gap-0.5">
            {group.items
              .filter((i) => i.visible !== false)
              .map(({ href, label, icon: Icon, soon, notUnder = [] }) => {
                const active = href === pathname || (href !== "/admin" && href !== "/account" && pathname.startsWith(href)
                  && !notUnder.some((p) => pathname.startsWith(p)));
                const base = "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors";
                if (soon) {
                  return (
                    <li key={label}>
                      <span className={cn(base, "cursor-not-allowed opacity-50")} title={`Arrives in ${soon}`}>
                        <Icon className="size-4" />
                        <span className="flex-1">{label}</span>
                        <span className="text-[10px]">{soon}</span>
                      </span>
                    </li>
                  );
                }
                return (
                  <li key={href}>
                    <Link
                      href={href}
                      onClick={() => setOpen(false)}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        base,
                        dark
                          ? active
                            ? "bg-sidebar-accent font-medium text-white"
                            : "text-sidebar-foreground/85 hover:bg-sidebar-accent/60"
                          : active
                            ? "bg-secondary font-medium text-secondary-foreground"
                            : "text-foreground/80 hover:bg-muted",
                      )}
                    >
                      <Icon className="size-4" />
                      {label}
                    </Link>
                  </li>
                );
              })}
          </ul>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 w-64 border-r transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
          dark ? "border-transparent bg-sidebar text-sidebar-foreground" : "bg-card",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        {sidebar}
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur sm:px-6">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen((o) => !o)} aria-label="Toggle menu">
            {open ? <X /> : <Menu />}
          </Button>
          <div className="ml-auto flex items-center gap-3">
            {headerExtra}
            <div className="hidden text-right sm:block">
              <p className="text-sm leading-tight font-medium" data-testid="current-user-name">{user?.full_name}</p>
              <p className="text-xs text-muted-foreground">{user?.role_name || ROLE_LABEL[user?.role]}</p>
            </div>
            <span className="flex size-9 items-center justify-center rounded-full bg-secondary text-sm font-semibold text-secondary-foreground">
              {user?.full_name?.[0]?.toUpperCase()}
            </span>
            <Button variant="outline" size="sm" onClick={handleLogout}>
              <LogOut /> Sign out
            </Button>
          </div>
        </header>
        <main className="flex-1 px-4 py-8 sm:px-8">{children}</main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, actions }) {
  return (
    <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground [overflow-wrap:anywhere]">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

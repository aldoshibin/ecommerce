import { BadgePercent, ShieldCheck, Truck } from "lucide-react";
import { Logo } from "@/components/shared/Logo";

const POINTS = [
  { icon: BadgePercent, title: "Member-only prices", text: "Silver, Gold and Platinum members save on every order." },
  { icon: Truck, title: "Fast local delivery", text: "Track every order from packing to your doorstep." },
  { icon: ShieldCheck, title: "GST invoices, always", text: "Download a proper tax invoice for every purchase." },
];

export default function AuthLayout({ children }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-sidebar p-12 text-sidebar-foreground lg:flex lg:flex-col">
        <Logo inverted />
        <div className="mt-auto max-w-md">
          <p className="text-sm font-medium tracking-wide text-accent uppercase">Fresh every morning</p>
          <h2 className="mt-3 text-4xl leading-tight font-semibold text-balance">
            Your neighbourhood supermarket, now a tap away.
          </h2>
          <ul className="mt-10 space-y-6">
            {POINTS.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex gap-4">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-sidebar-accent text-accent">
                  <Icon className="size-5" />
                </span>
                <div>
                  <p className="font-medium">{title}</p>
                  <p className="text-sm text-sidebar-muted">{text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <div aria-hidden className="pointer-events-none absolute -top-24 -right-24 size-96 rounded-full bg-primary/30 blur-3xl" />
      </aside>
      <main className="flex flex-col px-6 py-10 sm:px-12">
        <div className="lg:hidden">
          <Logo />
        </div>
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">{children}</div>
      </main>
    </div>
  );
}

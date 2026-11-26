"use client";

import Link from "next/link";
import { Mail, MapPin, Phone } from "lucide-react";
import { Logo } from "@/components/shared/Logo";
import { useStore } from "./StoreProvider";

const PAGES = [
  ["about", "About us"], ["contact", "Contact us"], ["privacy", "Privacy policy"], ["terms", "Terms and conditions"], ["returns", "Return and refund policy"],
];

export function StoreFooter() {
  const { settings, categories, storeName } = useStore();
  const c = settings?.company ?? {};
  const address = [c.address, c.city, c.pincode].filter(Boolean).join(", ");
  return (
    <footer className="mt-16 border-t bg-secondary/40">
      <div className="mx-auto grid max-w-7xl gap-10 px-6 py-12 sm:grid-cols-2 lg:grid-cols-4">
        <div className="grid content-start gap-3">
          <Logo />
          <p className="text-sm text-muted-foreground">Prices include GST and never exceed MRP. A GST invoice comes with every order.</p>
        </div>
        <nav aria-label="Shop" className="grid content-start gap-2 text-sm">
          <p className="font-medium">Shop</p>
          <Link className="text-muted-foreground hover:text-foreground" href="/shop">All products</Link>
          {categories.filter((x) => x.count > 0).slice(0, 5).map((x) => (
            <Link key={x.slug} className="text-muted-foreground hover:text-foreground" href={`/category/${x.slug}`}>{x.name}</Link>
          ))}
          <Link className="text-muted-foreground hover:text-foreground" href="/membership">Membership plans</Link>
        </nav>
        <nav aria-label="Information" className="grid content-start gap-2 text-sm">
          <p className="font-medium">Information</p>
          {PAGES.map(([slug, label]) => <Link key={slug} className="text-muted-foreground hover:text-foreground" href={`/pages/${slug}`}>{label}</Link>)}
        </nav>
        {(c.phone || c.email || address) && <address className="grid content-start gap-2 text-sm not-italic">
          <p className="font-medium">Get in touch</p>
          {c.phone && <a className="flex items-center gap-2 text-muted-foreground hover:text-foreground" href={`tel:${c.phone}`}><Phone className="size-4" />{c.phone}</a>}
          {c.email && <a className="flex items-center gap-2 text-muted-foreground hover:text-foreground" href={`mailto:${c.email}`}><Mail className="size-4" />{c.email}</a>}
          {address && <p className="flex gap-2 text-muted-foreground"><MapPin className="mt-0.5 size-4 shrink-0" />{address}</p>}
        </address>}
      </div>
      <p className="border-t py-5 text-center text-xs text-muted-foreground">© {new Date().getFullYear()} {c.name || storeName}. All rights reserved.</p>
    </footer>
  );
}

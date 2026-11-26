"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Bell, ChevronDown, Crown, GitCompare, Heart, LayoutGrid, Menu, Search, ShoppingCart, User, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Logo } from "@/components/shared/Logo";
import { homeFor, useAuth } from "@/context/AuthContext";
import { compareList } from "@/lib/local-list";
import { cn } from "@/lib/utils";
import { storeService } from "@/services/store.service";
import { useStore } from "./StoreProvider";
import { useCart } from "./CartProvider";

/** Search box with live suggestions (products and categories); Enter goes to the results page. */
function SearchBox({ className, autoFocus, onDone }) {
  const router = useRouter();
  const params = useSearchParams();
  const pathname = usePathname();
  const [q, setQ] = useState(pathname === "/search" ? params.get("q") ?? "" : "");
  const [s, setS] = useState({ products: [], categories: [] });
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const listId = useId();
  const boxRef = useRef(null);

  useEffect(() => {
    const term = q.trim();
    let alive = true;
    const t = setTimeout(() => {
      if (term.length < 2) return alive && setS({ products: [], categories: [] });
      storeService.suggest(term).then((r) => alive && setS(r)).catch(() => {});
      return undefined;
    }, 200);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [q]);

  useEffect(() => {
    const close = (e) => !boxRef.current?.contains(e.target) && setOpen(false);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);

  const options = [
    ...s.products.map((p) => ({ key: `p-${p.slug}`, label: p.name, href: `/product/${p.slug}`, kind: "Product" })),
    ...s.categories.map((c) => ({ key: `c-${c.slug}`, label: c.name, href: `/category/${c.slug}`, kind: "Category" })),
  ];
  const go = (href) => {
    setOpen(false);
    onDone?.();
    router.push(href);
  };
  const submit = (e) => {
    e.preventDefault();
    if (active >= 0 && options[active]) return go(options[active].href);
    const term = q.trim();
    if (term) go(`/search?q=${encodeURIComponent(term)}`);
    return undefined;
  };

  return (
    <form role="search" onSubmit={submit} className={cn("relative", className)} ref={boxRef}>
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <input
        type="search" value={q} autoFocus={autoFocus} placeholder="Search for ghee, rice, brands…" aria-label="Search products"
        role="combobox" aria-expanded={open && options.length > 0} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        onChange={(e) => { setQ(e.target.value); setOpen(true); setActive(-1); }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, options.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, -1)); }
          if (e.key === "Escape") setOpen(false);
        }}
        className="h-11 w-full rounded-full border bg-background pr-4 pl-10 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30"
      />
      {open && options.length > 0 && (
        <ul id={listId} role="listbox" aria-label="Suggestions" className="absolute z-50 mt-2 w-full overflow-hidden rounded-xl border bg-popover py-1 shadow-lg">
          {options.map((o, i) => (
            <li key={o.key} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
              <button type="button" onClick={() => go(o.href)}
                className={cn("flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm hover:bg-muted", i === active && "bg-muted")}>
                <span className="truncate">{o.label}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{o.kind}</span>
              </button>
            </li>
          ))}
          <li role="option" aria-selected={false}>
            <button type="submit" className="w-full border-t px-4 py-2 text-left text-sm font-medium text-primary hover:bg-muted">
              See all results for “{q.trim()}”
            </button>
          </li>
        </ul>
      )}
    </form>
  );
}

function CategoryBar() {
  const { categories } = useStore();
  const pathname = usePathname();
  const [open, setOpen] = useState(null);
  if (!categories.length) return null;
  return (
    <nav aria-label="Categories" className="hidden border-t md:block">
      <ul className="mx-auto flex max-w-7xl min-w-0 items-center gap-1 px-6" onMouseLeave={() => setOpen(null)}>
        <li className="shrink-0">
          <Link href="/shop" className={cn("flex h-11 items-center gap-1.5 px-3 text-sm font-medium hover:text-primary", pathname === "/shop" && "text-primary")}>
            <LayoutGrid className="size-4" /> All products
          </Link>
        </li>
        {categories.filter((c) => c.count > 0).slice(0, 8).map((c) => {
          const active = pathname === `/category/${c.slug}` || c.children.some((s) => pathname === `/category/${s.slug}`);
          const kids = c.children.filter((s) => s.count > 0);
          return (
            <li key={c.slug} className="relative min-w-0" onMouseEnter={() => setOpen(c.slug)}>
              <Link href={`/category/${c.slug}`} aria-haspopup={kids.length ? "true" : undefined} aria-expanded={kids.length ? open === c.slug : undefined}
                onFocus={() => setOpen(c.slug)}
                title={c.name}
                className={cn("flex h-11 min-w-0 items-center gap-1 px-3 text-sm whitespace-nowrap hover:text-primary", active && "font-medium text-primary")}>
                <span className="truncate">{c.name}</span>{kids.length > 0 && <ChevronDown className="size-3.5 shrink-0 opacity-60" />}
              </Link>
              {kids.length > 0 && open === c.slug && (
                <ul className="absolute top-full left-0 z-40 min-w-52 rounded-xl border bg-popover p-1.5 shadow-lg">
                  {kids.map((s) => (
                    <li key={s.slug}>
                      <Link href={`/category/${s.slug}`} onClick={() => setOpen(null)}
                        className="flex justify-between gap-6 rounded-md px-3 py-2 text-sm hover:bg-muted">
                        {s.name}<span className="text-xs text-muted-foreground">{s.count}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
        <li className="ml-auto shrink-0">
          <Link href="/membership" className="flex h-11 items-center gap-1.5 px-3 text-sm font-medium whitespace-nowrap text-[oklch(0.5_0.12_70)] hover:underline">
            <Crown className="size-4" /> Membership
          </Link>
        </li>
      </ul>
    </nav>
  );
}

function IconLink({ href, label, count, children, testId }) {
  return (
    <Link href={href} aria-label={count ? `${label} (${count})` : label} data-testid={testId}
      className="relative grid size-10 place-items-center rounded-full hover:bg-muted">
      {children}
      {count > 0 && (
        <span className="absolute -top-0.5 -right-0.5 grid min-w-5 place-items-center rounded-full bg-primary px-1 text-[11px] font-semibold text-primary-foreground tabular">
          {count}
        </span>
      )}
    </Link>
  );
}

export function StoreHeader() {
  const { user, status } = useAuth();
  const { wishlistCount, categories, isCustomer, unread } = useStore();
  const { count: cartCount } = useCart();
  const compare = compareList.useList();
  const [menu, setMenu] = useState(false);

  return (
    <header className="sticky top-0 z-30 border-b bg-background/90 backdrop-blur supports-[backdrop-filter]:bg-background/75">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4 md:px-6">
        <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={() => setMenu(true)}><Menu /></Button>
        <Logo className="shrink-0" compact />
        <SearchBox className="hidden flex-1 md:block md:max-w-xl md:mx-auto" />
        <div className="ml-auto flex items-center gap-1">
          <span className="hidden sm:contents"><IconLink href="/compare" label="Compare" count={compare.length}><GitCompare className="size-5" /></IconLink></span>
          <IconLink href="/wishlist" label="Wishlist" count={wishlistCount}><Heart className="size-5" /></IconLink>
          {isCustomer && <IconLink href="/account/notifications" label="Notifications" count={unread} testId="header-bell"><Bell className="size-5" /></IconLink>}
          <IconLink href="/cart" label="Cart" count={cartCount} testId="header-cart"><ShoppingCart className="size-5" /></IconLink>
          {status === "loading" ? <span className="size-10" /> : user ? (
            <Button asChild variant="ghost" className="gap-2 rounded-full">
              <Link href={homeFor(user)}><User className="size-5" /><span className="hidden lg:inline">{user.full_name.split(" ")[0]}</span></Link>
            </Button>
          ) : (
            <Button asChild className="rounded-full"><Link href="/login">Sign in</Link></Button>
          )}
        </div>
      </div>
      <div className="px-4 pb-3 md:hidden"><SearchBox /></div>
      <CategoryBar />

      <Dialog open={menu} onOpenChange={setMenu}>
        <DialogContent className="top-0 left-0 h-full max-h-none w-80 max-w-[85vw] translate-x-0 translate-y-0 overflow-y-auto rounded-none p-0" showCloseButton={false}>
          <div className="flex items-center justify-between border-b px-4 py-3">
            <DialogTitle className="text-base">Shop by category</DialogTitle>
            <Button variant="ghost" size="icon" aria-label="Close menu" onClick={() => setMenu(false)}><X /></Button>
          </div>
          <nav aria-label="Mobile categories" className="grid p-2">
            <Link href="/shop" onClick={() => setMenu(false)} className="rounded-md px-3 py-2.5 font-medium hover:bg-muted">All products</Link>
            {categories.filter((c) => c.count > 0).map((c) => (
              <div key={c.slug}>
                <Link href={`/category/${c.slug}`} onClick={() => setMenu(false)} className="block rounded-md px-3 py-2.5 font-medium hover:bg-muted">{c.name}</Link>
                {c.children.filter((s) => s.count > 0).map((s) => (
                  <Link key={s.slug} href={`/category/${s.slug}`} onClick={() => setMenu(false)}
                    className="block rounded-md py-2 pr-3 pl-7 text-sm text-muted-foreground hover:bg-muted">{s.name}</Link>
                ))}
              </div>
            ))}
            <Link href="/membership" onClick={() => setMenu(false)} className="mt-2 rounded-md border-t px-3 py-2.5 font-medium text-[oklch(0.5_0.12_70)]">Membership plans</Link>
          </nav>
        </DialogContent>
      </Dialog>
    </header>
  );
}

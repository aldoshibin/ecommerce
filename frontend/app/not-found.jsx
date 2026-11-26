import Link from "next/link";
import { Home, ShoppingBasket } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Logo } from "@/components/shared/Logo";

export const metadata = { title: "Page not found" };

/** Shown for any address that doesn't exist. */
export default function NotFound() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 px-6 py-16 text-center">
      <Logo />
      <div className="grid gap-2">
        <p className="text-sm font-semibold text-primary">404</p>
        <h1 className="text-3xl font-semibold tracking-tight">We couldn&apos;t find that page</h1>
        <p className="max-w-md text-muted-foreground">The link may be old or mistyped. Try the shop, or head back to the home page.</p>
      </div>
      <div className="flex flex-wrap justify-center gap-3">
        <Button asChild><Link href="/shop"><ShoppingBasket /> Go to the shop</Link></Button>
        <Button asChild variant="outline"><Link href="/"><Home /> Home page</Link></Button>
      </div>
    </main>
  );
}

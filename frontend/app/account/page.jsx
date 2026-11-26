"use client";

import Link from "next/link";
import { Mail, MapPin, Package, Phone, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/layout/DashboardShell";
import { OrderStats } from "@/components/orders/OrderStats";
import { useAuth } from "@/context/AuthContext";

const dateFmt = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" });

export default function AccountOverviewPage() {
  const { user } = useAuth();
  return (
    <>
      <PageHeader title={`Hi, ${user.full_name.split(" ")[0]}`} description="Your orders, profile, addresses and security." />
      <div className="mb-6"><OrderStats /></div>
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
            <CardDescription>Member since {dateFmt.format(new Date(user.created_at))}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            <p className="text-base font-medium">{user.full_name}</p>
            <p className="flex items-center gap-2 text-muted-foreground">
              <Mail className="size-4" /> {user.email}
            </p>
            <p className="flex items-center gap-2 text-muted-foreground">
              <Phone className="size-4" /> {user.phone || "No mobile number added"}
            </p>
          </CardContent>
        </Card>
        <Card className="bg-gradient-to-br from-accent/60 to-card">
          <CardHeader>
            <CardTitle>Quick links</CardTitle>
            <CardDescription>Orders, payments, membership and addresses.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild>
              <Link href="/account/orders">
                <Package /> My orders
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/account/addresses">
                <MapPin /> Manage addresses
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/account/security">
                <ShieldCheck /> Change password
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

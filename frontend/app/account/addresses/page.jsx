"use client";

import { useState } from "react";
import { MapPin, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { PageHeader } from "@/components/layout/DashboardShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { addressService } from "@/services/address.service";
import { apiErrorMessage } from "@/lib/utils";
import { useApiQuery } from "@/hooks/useApiQuery";
import { AddressForm } from "./AddressForm";

export default function AddressesPage() {
  const { data: items, error: loadError, reload: load } = useApiQuery(addressService.list);
  const [mode, setMode] = useState(null); // null | "new" | address id being edited

  const create = async (values) => {
    await addressService.create(values);
    toast.success("Address saved");
    setMode(null);
    load();
  };

  const update = (id) => async (values) => {
    await addressService.update(id, values);
    toast.success("Address updated");
    setMode(null);
    load();
  };

  const run = async (fn, msg) => {
    try {
      await fn();
      toast.success(msg);
      load();
    } catch (e) {
      toast.error(apiErrorMessage(e));
    }
  };

  return (
    <>
      <PageHeader
        title="Addresses"
        description="Your saved delivery addresses. The default is pre-selected at checkout."
        actions={
          mode !== "new" && (
            <Button onClick={() => setMode("new")}>
              <Plus /> Add address
            </Button>
          )
        }
      />

      {mode === "new" && (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>New address</CardTitle>
          </CardHeader>
          <CardContent>
            <AddressForm onSubmit={create} onCancel={() => setMode(null)} />
          </CardContent>
        </Card>
      )}

      {loadError ? (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-6 text-sm">
          {loadError}{" "}
          <Button variant="link" onClick={load}>
            Retry
          </Button>
        </div>
      ) : items === null ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      ) : items.length === 0 && mode !== "new" ? (
        <EmptyState
          icon={MapPin}
          title="No saved addresses"
          description="Add an address now to check out faster later."
          action={
            <Button onClick={() => setMode("new")}>
              <Plus /> Add address
            </Button>
          }
        />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2" data-testid="address-list">
          {items.map((a) =>
            mode === a.id ? (
              <li key={a.id} className="md:col-span-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Edit address</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <AddressForm initial={a} onSubmit={update(a.id)} onCancel={() => setMode(null)} submitLabel="Update address" />
                  </CardContent>
                </Card>
              </li>
            ) : (
              <li key={a.id}>
                <Card className="h-full gap-4">
                  <CardHeader className="flex flex-row items-center justify-between">
                    <CardTitle className="flex items-center gap-2">
                      {a.label || "Address"}
                      {a.is_default && <Badge variant="accent">Default</Badge>}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="grid gap-1 text-sm">
                    <p className="font-medium">{a.full_name}</p>
                    <p className="text-muted-foreground">
                      {[a.line1, a.line2, a.landmark].filter(Boolean).join(", ")}
                    </p>
                    <p className="text-muted-foreground">
                      {a.city}, {a.state} – {a.pincode}
                    </p>
                    <p className="text-muted-foreground">+91 {a.phone}</p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button size="sm" variant="outline" onClick={() => setMode(a.id)}>
                        <Pencil /> Edit
                      </Button>
                      {!a.is_default && (
                        <Button size="sm" variant="outline" onClick={() => run(() => addressService.setDefault(a.id), "Default address updated")}>
                          <Star /> Set default
                        </Button>
                      )}
                      <AlertDialog>
                        <AlertDialogTrigger asChild>
                          <Button size="sm" variant="ghost" className="text-destructive hover:text-destructive">
                            <Trash2 /> Delete
                          </Button>
                        </AlertDialogTrigger>
                        <AlertDialogContent>
                          <AlertDialogHeader>
                            <AlertDialogTitle>Delete this address?</AlertDialogTitle>
                            <AlertDialogDescription>
                              {a.line1}, {a.city}. Past orders keep their own copy of the address.
                            </AlertDialogDescription>
                          </AlertDialogHeader>
                          <AlertDialogFooter>
                            <AlertDialogCancel>Cancel</AlertDialogCancel>
                            <AlertDialogAction variant="destructive" onClick={() => run(() => addressService.remove(a.id), "Address deleted")}>
                              Delete
                            </AlertDialogAction>
                          </AlertDialogFooter>
                        </AlertDialogContent>
                      </AlertDialog>
                    </div>
                  </CardContent>
                </Card>
              </li>
            ),
          )}
        </ul>
      )}
    </>
  );
}

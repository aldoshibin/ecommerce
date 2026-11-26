"use client";

import { BadgeCheck, BarChart3, Bell, Boxes, Calculator, CreditCard, Crown, FileText, FolderTree, GalleryHorizontal, LayoutDashboard, MessageSquareText, Package, Receipt, RotateCcw, ScrollText, Settings, ShieldCheck, ShoppingCart, Tag, Tags, Truck, UserCog, Users, Warehouse } from "lucide-react";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { RequireAuth } from "@/components/shared/RequireAuth";
import { useAuth } from "@/context/AuthContext";

function AdminFrame({ children }) {
  const { isSuperAdmin, hasPermission } = useAuth();
  const nav = [
    { section: "Overview", items: [{ href: "/admin", label: "Dashboard", icon: LayoutDashboard }] },
    {
      section: "Catalogue",
      items: [
        { href: "/admin/products", label: "Products", icon: Package, visible: hasPermission("products.manage") },
        { href: "/admin/categories", label: "Categories", icon: FolderTree, visible: hasPermission("categories.manage") },
        { href: "/admin/brands", label: "Brands", icon: Tag, visible: hasPermission("categories.manage") },
        { href: "/admin/inventory", label: "Inventory", icon: Warehouse,
          visible: ["inventory.manage", "purchases.manage", "products.manage"].some(hasPermission) },
        { href: "/admin/purchases", label: "Purchase orders", icon: Boxes, visible: hasPermission("purchases.manage") },
        { href: "/admin/suppliers", label: "Suppliers", icon: Truck, visible: hasPermission("purchases.manage") },
      ],
    },
    {
      section: "Pricing",
      items: [
        { href: "/admin/memberships", label: "Membership plans", icon: Crown, visible: hasPermission("memberships.manage"),
          notUnder: ["/admin/memberships/members"] },
        { href: "/admin/memberships/members", label: "Members", icon: BadgeCheck, visible: hasPermission("memberships.manage") },
        { href: "/admin/coupons", label: "Vouchers", icon: Tags, visible: hasPermission("coupons.manage") },
        { href: "/admin/pricing", label: "Price calculator", icon: Calculator,
          visible: hasPermission("products.manage") || hasPermission("coupons.manage") },
      ],
    },
    {
      section: "Storefront",
      items: [
        { href: "/admin/banners", label: "Banners", icon: GalleryHorizontal, visible: hasPermission("content.manage") },
        { href: "/admin/notifications", label: "Notifications & offers", icon: Bell, visible: hasPermission("notifications.manage") },
        { href: "/admin/pages", label: "Website pages", icon: FileText, visible: hasPermission("content.manage") },
        { href: "/admin/reviews", label: "Reviews", icon: MessageSquareText, visible: hasPermission("content.manage") },
      ],
    },
    {
      section: "Sales",
      items: [
        { href: "/admin/orders", label: "Orders", icon: ShoppingCart, visible: hasPermission("orders.manage") },
        { href: "/admin/payments", label: "Payments", icon: CreditCard, visible: hasPermission("payments.manage") },
        { href: "/admin/returns", label: "Returns", icon: RotateCcw, visible: hasPermission("returns.manage") },
        { href: "/admin/shipping", label: "Shipping", icon: Truck, visible: hasPermission("shipping.manage") || hasPermission("orders.manage") },
        { href: "/admin/invoices", label: "Invoices", icon: Receipt, visible: hasPermission("orders.manage") || hasPermission("reports.view") },
        { href: "/admin/customers", label: "Customers", icon: Users, visible: hasPermission("customers.manage") },
        { href: "/admin/reports", label: "Reports", icon: BarChart3, visible: hasPermission("reports.view") },
      ],
    },
    {
      section: "Administration",
      items: [
        { href: "/admin/staff", label: "Staff", icon: UserCog, visible: hasPermission("admins.manage") },
        { href: "/admin/roles", label: "Roles & permissions", icon: ShieldCheck, visible: isSuperAdmin },
        { href: "/admin/settings", label: "Settings", icon: Settings, visible: hasPermission("settings.manage") },
        { href: "/admin/audit-logs", label: "Audit log", icon: ScrollText, visible: hasPermission("audit.view") },
      ],
    },
  ];
  return <DashboardShell nav={nav}>{children}</DashboardShell>;
}

export function AdminLayoutClient({ children }) {
  return (
    <RequireAuth staff>
      <AdminFrame>{children}</AdminFrame>
    </RequireAuth>
  );
}

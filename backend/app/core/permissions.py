"""Single source of truth for roles and permission codes.

The seed script syncs these into the `roles`, `permissions` and `role_permissions`
tables. Super Admin is granted every permission implicitly (see deps.require_permissions)
and explicitly in the DB so reports/UI can list them.
"""


class RoleCode:
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    CUSTOMER = "customer"

    STAFF = {SUPER_ADMIN, ADMIN}          # the built-in staff roles; custom roles are staff too (see is_staff)
    SYSTEM = {SUPER_ADMIN, ADMIN, CUSTOMER}


def is_staff(role_code: str | None) -> bool:
    """Every role except Customer is a staff role: Super Admin, Admin and any custom role (e.g. "Purchase")."""
    return bool(role_code) and role_code != RoleCode.CUSTOMER


# code -> (module, description)
PERMISSIONS: dict[str, tuple[str, str]] = {
    # administration (super admin only by default)
    "roles.manage": ("administration", "Manage roles and permissions"),
    "admins.manage": ("administration", "Create, edit and deactivate admin users"),
    "settings.manage": ("administration", "Change system configuration"),
    "audit.view": ("administration", "View audit logs"),
    "transactions.view_all": ("administration", "View every financial transaction"),
    # catalogue
    "products.manage": ("catalogue", "Create, edit, activate and delete products"),
    "products.view_cost": ("catalogue", "See purchase cost / margin of products"),
    "categories.manage": ("catalogue", "Manage categories and brands"),
    # inventory & purchasing
    "inventory.manage": ("inventory", "Adjust stock and view stock ledger"),
    "purchases.manage": ("purchases", "Manage suppliers, purchase orders and receipts"),
    # pricing
    "memberships.manage": ("pricing", "Manage membership plans and membership pricing"),
    "coupons.manage": ("pricing", "Manage vouchers / coupons"),
    # sales
    "content.manage": ("storefront", "Manage banners, website pages and product reviews"),
    "customers.manage": ("sales", "View and manage customers"),
    "orders.manage": ("sales", "View and update orders"),
    "payments.manage": ("sales", "View payments and issue refunds"),
    "returns.manage": ("sales", "Process returns"),
    "shipping.manage": ("sales", "Manage shipping methods and shipments"),
    "notifications.manage": ("sales", "Edit notification templates, send offers, view the delivery log"),
    # reporting
    "reports.view": ("reports", "View sales, GST and inventory reports"),
    "reports.profit": ("reports", "View purchase value, profit and P&L"),
}

ADMIN_DEFAULT_PERMISSIONS: set[str] = {
    "products.manage",
    "categories.manage",
    "inventory.manage",
    "purchases.manage",
    "memberships.manage",
    "coupons.manage",
    "content.manage",
    "customers.manage",
    "orders.manage",
    "payments.manage",
    "returns.manage",
    "shipping.manage",
    "notifications.manage",
    "reports.view",
}

ROLES: dict[str, dict] = {
    RoleCode.SUPER_ADMIN: {
        "name": "Super Admin",
        "description": "Full system access",
        "permissions": set(PERMISSIONS),
    },
    RoleCode.ADMIN: {
        "name": "Admin",
        "description": "Store operations",
        "permissions": ADMIN_DEFAULT_PERMISSIONS,
    },
    RoleCode.CUSTOMER: {
        "name": "Customer",
        "description": "Storefront customer",
        "permissions": set(),
    },
}

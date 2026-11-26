import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const post = (url, body) => api.post(url, body ?? {}).then((r) => r.data);

export const supplierService = {
  list: (params) => get("/admin/suppliers", params),
  active: () => get("/admin/suppliers", { status: "active", page_size: 100 }).then((d) => d.items),
  get: (id) => get(`/admin/suppliers/${id}`),
  create: (payload) => post("/admin/suppliers", payload),
  update: (id, payload) => api.patch(`/admin/suppliers/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/suppliers/${id}`),
};

export const purchaseService = {
  list: (params) => get("/admin/purchase-orders", params),
  get: (id) => get(`/admin/purchase-orders/${id}`),
  preview: (payload) => post("/admin/purchase-orders/preview", payload),
  create: (payload) => post("/admin/purchase-orders", payload),
  update: (id, payload) => api.put(`/admin/purchase-orders/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/purchase-orders/${id}`),
  place: (id) => post(`/admin/purchase-orders/${id}/place`),
  cancel: (id, reason) => post(`/admin/purchase-orders/${id}/cancel`, { reason }),
  close: (id, reason) => post(`/admin/purchase-orders/${id}/close`, { reason }),
  createReceipt: (id, payload) => post(`/admin/purchase-orders/${id}/receipts`, payload),
  confirmReceipt: (id, rid, update_product_cost) => post(`/admin/purchase-orders/${id}/receipts/${rid}/confirm`, { update_product_cost }),
  deleteReceipt: (id, rid) => api.delete(`/admin/purchase-orders/${id}/receipts/${rid}`).then((r) => r.data),
  createReturn: (id, payload) => post(`/admin/purchase-orders/${id}/returns`, payload),
  payments: (params) => get("/admin/supplier-payments", params),
  recordPayment: (payload) => post("/admin/supplier-payments", payload),
};

export const inventoryService = {
  list: (params) => get("/admin/inventory", params),
  summary: () => get("/admin/inventory/summary"),
  search: (q, active_only = false) => get("/admin/inventory/variants/search", { q, active_only }),
  adjust: (payload) => post("/admin/inventory/adjustments", payload),
  ledger: (params) => get("/admin/inventory/ledger", params),
};

export const PO_STATUS = {
  draft: { label: "Draft", tone: "muted" },
  ordered: { label: "Ordered", tone: "info" },
  partially_received: { label: "Partly received", tone: "warning" },
  received: { label: "Received", tone: "success" },
  cancelled: { label: "Cancelled", tone: "danger" },
  closed: { label: "Closed", tone: "muted" },
};

export const PAYMENT_STATUS = {
  nothing_due: { label: "Nothing due", tone: "muted" },
  unpaid: { label: "Unpaid", tone: "danger" },
  partial: { label: "Part paid", tone: "warning" },
  paid: { label: "Paid", tone: "success" },
};

export const PAYMENT_MODES = [
  { value: "bank_transfer", label: "Bank transfer (NEFT/RTGS/IMPS)" },
  { value: "upi", label: "UPI" },
  { value: "cheque", label: "Cheque" },
  { value: "cash", label: "Cash" },
  { value: "card", label: "Card" },
];

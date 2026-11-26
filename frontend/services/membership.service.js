import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const post = (url, body) => api.post(url, body ?? {}).then((r) => r.data);
const put = (url, body) => api.put(url, body).then((r) => r.data);

/** Staff side (memberships.manage). All amounts come from the API; nothing is calculated here. */
export const planAdminService = {
  list: () => get("/admin/memberships/plans"),
  get: (id) => get(`/admin/memberships/plans/${id}`),
  create: (payload) => post("/admin/memberships/plans", payload),
  update: (id, payload) => api.patch(`/admin/memberships/plans/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/memberships/plans/${id}`),
  setCategoryRule: (id, payload) => put(`/admin/memberships/plans/${id}/category-rules`, payload),
  setProductRule: (id, payload) => put(`/admin/memberships/plans/${id}/product-rules`, payload),
  removeRule: (id, kind, ruleId) => api.delete(`/admin/memberships/plans/${id}/${kind}-rules/${ruleId}`).then((r) => r.data),
  productPrices: (productId) => get(`/admin/memberships/product-prices/${productId}`),
};

export const memberAdminService = {
  list: (params) => get("/admin/memberships/members", params),
  get: (id) => get(`/admin/memberships/members/${id}`),
  activate: (id, payload) => post(`/admin/memberships/members/${id}/activate`, payload),
  cancel: (id, payload) => post(`/admin/memberships/members/${id}/cancel`, payload),
  grant: (payload) => post("/admin/memberships/members/grant", payload),
};

/** Customer side. */
export const membershipService = {
  plans: () => get("/memberships/plans"),
  me: () => get("/memberships/me"),
  popup: () => get("/memberships/popup"),
  purchase: (plan_id) => post("/memberships/purchase", { plan_id }),
  cancelRequest: (id) => post(`/memberships/me/${id}/cancel`),
};

export const COUNTER_METHODS = [
  { value: "cash", label: "Cash" },
  { value: "upi", label: "UPI" },
  { value: "card", label: "Card" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "cheque", label: "Cheque" },
];

export const MEMBERSHIP_STATUS = {
  pending: { tone: "warning", label: "Awaiting payment" },
  active: { tone: "success", label: "Active" },
  expired: { tone: "muted", label: "Expired" },
  cancelled: { tone: "danger", label: "Cancelled" },
  upgraded: { tone: "info", label: "Upgraded" },
};

export const KIND_LABEL = { new: "New", renewal: "Renewal", upgrade: "Upgrade", complimentary: "Complimentary" };

/** "10.00" percentage → "10% off"; fixed → "₹50 off" (display only). */
export function discountLabel(type, value) {
  const n = Number(value);
  if (!n) return "No default discount";
  if (type === "percentage") return `${n}% off`;
  if (type === "price") return `Member price ₹${n}`;
  return `₹${n} off per item`;
}

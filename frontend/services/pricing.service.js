import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const post = (url, body) => api.post(url, body ?? {}).then((r) => r.data);

/** Vouchers (coupons.manage). */
export const couponAdminService = {
  list: (params) => get("/admin/coupons", params),
  get: (id) => get(`/admin/coupons/${id}`),
  create: (payload) => post("/admin/coupons", payload),
  update: (id, payload) => api.put(`/admin/coupons/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/coupons/${id}`),
};

/** Every price shown anywhere comes from these quotes — the browser never calculates money. */
export const pricingService = {
  quote: (payload) => post("/pricing/quote", payload),
  staffQuote: (payload) => post("/admin/pricing/quote", payload),
  myCoupons: () => get("/coupons/mine"),
};

export const COUPON_TYPES = [
  { value: "percentage", label: "Percentage off" },
  { value: "fixed", label: "Fixed amount off" },
  { value: "free_shipping", label: "Free shipping" },
];

export const COUPON_STATUS = {
  active: { tone: "success", label: "Active" },
  scheduled: { tone: "info", label: "Scheduled" },
  expired: { tone: "muted", label: "Expired" },
  used_up: { tone: "warning", label: "Used up" },
  inactive: { tone: "muted", label: "Inactive" },
};

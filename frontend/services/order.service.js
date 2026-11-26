import api from "@/lib/api";

const data = (p) => p.then((r) => r.data);

/** Signed-in customer's cart. Every response carries a fresh server quote (the browser never prices). */
export const cartService = {
  get: (params) => data(api.get("/cart", { params })),
  setItem: (variantId, quantity) => data(api.put("/cart/items", { variant_id: variantId, quantity: String(quantity) })),
  remove: (variantId) => data(api.delete(`/cart/items/${variantId}`)),
  merge: (items) => data(api.post("/cart/merge", { items })),
  applyCoupon: (code) => data(api.put("/cart/coupon", { code })),
  removeCoupon: () => data(api.delete("/cart/coupon")),
  guest: (items, couponCode) => data(api.post("/cart/guest", { items, coupon_code: couponCode || null })),
};

export const orderService = {
  checkoutOptions: () => data(api.get("/checkout/options")),
  place: (payload) => data(api.post("/orders", payload)),
  list: (params) => data(api.get("/orders", { params })),
  stats: () => data(api.get("/orders/stats")),
  get: (id) => data(api.get(`/orders/${id}`)),
  cancel: (id, reason) => data(api.post(`/orders/${id}/cancel`, { reason })),
  pay: (id) => data(api.post(`/orders/${id}/pay`)),
  payments: (params) => data(api.get("/payments", { params })),
};

export const paymentService = {
  payMembership: (id) => data(api.post(`/payments/membership/${id}`)),
  verify: (cb) => data(api.post("/payments/verify", cb)),
  failed: (payload) => data(api.post("/payments/failed", payload)),
  fakeCheckout: (gatewayOrderId, outcome, method) =>
    data(api.post("/payments/fake-checkout", { gateway_order_id: gatewayOrderId, outcome, method })),
};

export const orderAdminService = {
  list: (params) => data(api.get("/admin/orders", { params })),
  summary: () => data(api.get("/admin/orders/summary")),
  get: (id) => data(api.get(`/admin/orders/${id}`)),
  setStatus: (id, status, note) => data(api.post(`/admin/orders/${id}/status`, { status, note: note || null })),
  cancel: (id, reason) => data(api.post(`/admin/orders/${id}/cancel`, { reason })),
  refund: (id, payload) => data(api.post(`/admin/orders/${id}/refund`, payload)),
  clearAttention: (id) => data(api.post(`/admin/orders/${id}/clear-attention`)),
  payments: (params) => data(api.get("/admin/payments", { params })),
};

export const ORDER_STATUS = {
  pending: { label: "Awaiting payment", tone: "warning" },
  confirmed: { label: "Confirmed", tone: "info" },
  processing: { label: "Processing", tone: "info" },
  packed: { label: "Packed", tone: "info" },
  shipped: { label: "Shipped", tone: "info" },
  out_for_delivery: { label: "Out for delivery", tone: "info" },
  delivered: { label: "Delivered", tone: "success" },
  cancelled: { label: "Cancelled", tone: "muted" },
  returned: { label: "Returned", tone: "muted" },
  refunded: { label: "Refunded", tone: "muted" },
};

export const PAYMENT_STATUS = {
  pending: { label: "Payment pending", tone: "warning" },
  failed: { label: "Payment failed", tone: "danger" },
  paid: { label: "Paid", tone: "success" },
  cod_pending: { label: "Cash on delivery", tone: "info" },
  partially_refunded: { label: "Partly refunded", tone: "warning" },
  refunded: { label: "Refunded", tone: "muted" },
  void: { label: "Not charged", tone: "muted" },
};

export const PAY_METHOD = { upi: "UPI", card: "Card", netbanking: "Net banking", wallet: "Wallet", cash: "Cash", emi: "EMI" };

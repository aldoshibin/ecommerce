import api from "@/lib/api";
import { downloadFile } from "@/lib/download";

const data = (p) => p.then((r) => r.data);

/** Public delivery information (methods, pickup, PIN-code check). */
export const deliveryService = {
  info: () => data(api.get("/store/delivery")),
  check: (pincode, methodId) => data(api.get("/store/delivery/check", { params: { pincode, ...(methodId ? { method_id: methodId } : {}) } })),
};

/** Customer: invoices, credit notes and returns. */
export const accountDocsService = {
  documents: (params) => data(api.get("/account/invoices", { params })),
  download: (id, number) => downloadFile(`/account/invoices/${id}/pdf`, `${number.replaceAll("/", "-")}.pdf`),
  returnable: (orderId) => data(api.get(`/orders/${orderId}/returnable`)),
  requestReturn: (orderId, payload) => data(api.post(`/orders/${orderId}/returns`, payload)),
  returns: (params) => data(api.get("/account/returns", { params })),
  getReturn: (id) => data(api.get(`/account/returns/${id}`)),
  cancelReturn: (id) => data(api.post(`/account/returns/${id}/cancel`)),
};

/** Staff: shipping an order, invoices, returns, shipping setup and report. */
export const fulfilmentAdminService = {
  ship: (orderId, payload) => data(api.post(`/admin/orders/${orderId}/ship`, payload)),
  shipmentEvent: (orderId, payload) => data(api.post(`/admin/orders/${orderId}/shipment-events`, payload)),
  generateInvoice: (orderId) => data(api.post(`/admin/orders/${orderId}/invoice`)),
  invoices: (params) => data(api.get("/admin/invoices", { params })),
  invoice: (id) => data(api.get(`/admin/invoices/${id}`)),
  downloadInvoice: (id, number) => downloadFile(`/admin/invoices/${id}/pdf`, `${number.replaceAll("/", "-")}.pdf`),
  returns: (params) => data(api.get("/admin/returns", { params })),
  getReturn: (id) => data(api.get(`/admin/returns/${id}`)),
  approveReturn: (id, note) => data(api.post(`/admin/returns/${id}/approve`, { note: note || null })),
  rejectReturn: (id, reason) => data(api.post(`/admin/returns/${id}/reject`, { reason })),
  receiveReturn: (id, payload) => data(api.post(`/admin/returns/${id}/receive`, payload)),
  refundReturn: (id, payload) => data(api.post(`/admin/returns/${id}/refund`, payload)),
  methods: () => data(api.get("/admin/shipping/methods")),
  createMethod: (payload) => data(api.post("/admin/shipping/methods", payload)),
  updateMethod: (id, payload) => data(api.put(`/admin/shipping/methods/${id}`, payload)),
  deleteMethod: (id) => api.delete(`/admin/shipping/methods/${id}`),
  pincodes: (params) => data(api.get("/admin/shipping/pincodes", { params })),
  savePincodes: (pincodes) => data(api.post("/admin/shipping/pincodes", { pincodes })),
  deletePincode: (id) => api.delete(`/admin/shipping/pincodes/${id}`),
  partners: (params) => data(api.get("/admin/shipping/partners", { params })),
  createPartner: (payload) => data(api.post("/admin/shipping/partners", payload)),
  updatePartner: (id, payload) => data(api.put(`/admin/shipping/partners/${id}`, payload)),
  deletePartner: (id) => api.delete(`/admin/shipping/partners/${id}`),
  shipments: (params) => data(api.get("/admin/shipping/shipments", { params })),
  report: (params) => data(api.get("/admin/shipping/report", { params })),
};

export const RETURN_STATUS = {
  requested: { label: "Requested", tone: "warning" },
  approved: { label: "Approved", tone: "info" },
  received: { label: "Received", tone: "info" },
  refunded: { label: "Refunded", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

export const SHIPMENT_STATUS = {
  shipped: { label: "Shipped", tone: "info" },
  in_transit: { label: "In transit", tone: "info" },
  out_for_delivery: { label: "Out for delivery", tone: "warning" },
  failed_attempt: { label: "Attempt failed", tone: "danger" },
  delivered: { label: "Delivered", tone: "success" },
  returned_to_origin: { label: "Returned to sender", tone: "muted" },
};

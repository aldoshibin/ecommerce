import api from "@/lib/api";

const data = (p) => p.then((r) => r.data);

/** Customer: in-app notifications and marketing preferences. */
export const notificationService = {
  list: (params) => data(api.get("/account/notifications", { params })),
  unreadCount: () => data(api.get("/account/notifications/unread-count")),
  read: (id) => data(api.post(`/account/notifications/${id}/read`)),
  readAll: () => data(api.post("/account/notifications/read-all")),
  preferences: () => data(api.get("/account/preferences")),
  setPreferences: (payload) => data(api.put("/account/preferences", payload)),
};

/** Staff: message templates, offers and the delivery log. */
export const notificationAdminService = {
  templates: () => data(api.get("/admin/notifications/templates")),
  updateTemplate: (id, payload) => data(api.put(`/admin/notifications/templates/${id}`, payload)),
  testTemplate: (id) => data(api.post(`/admin/notifications/templates/${id}/test`)),
  outbox: (params) => data(api.get("/admin/notifications/outbox", { params })),
  retry: (id) => data(api.post(`/admin/notifications/outbox/${id}/retry`)),
  dispatch: () => data(api.post("/admin/notifications/dispatch")),
  campaigns: (params) => data(api.get("/admin/notifications/campaigns", { params })),
  audience: (params) => data(api.get("/admin/notifications/campaigns/audience", { params })),
  sendCampaign: (payload) => data(api.post("/admin/notifications/campaigns", payload)),
};

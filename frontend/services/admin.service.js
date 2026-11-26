import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);

export const staffService = {
  list: (params) => get("/admin/staff", params),
  get: (id) => get(`/admin/staff/${id}`),
  create: (payload) => api.post("/admin/staff", payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/admin/staff/${id}`, payload).then((r) => r.data),
  resetPassword: (id, new_password) => api.post(`/admin/staff/${id}/reset-password`, { new_password }).then((r) => r.data),
  remove: (id) => api.delete(`/admin/staff/${id}`),
};

export const customerAdminService = {
  list: (params) => get("/admin/customers", params),
  get: (id) => get(`/admin/customers/${id}`),
  setStatus: (id, is_active, reason) => api.patch(`/admin/customers/${id}/status`, { is_active, reason }).then((r) => r.data),
};

export const settingsService = {
  all: () => get("/admin/settings"),
  updateGroup: (group, values) => api.put(`/admin/settings/${group}`, values).then((r) => r.data),
  uploadLogo: (file) => {
    const form = new FormData();
    form.append("file", file);
    return api.post("/admin/settings/company/logo", form, { headers: { "Content-Type": "multipart/form-data" } }).then((r) => r.data);
  },
  removeLogo: () => api.delete("/admin/settings/company/logo").then((r) => r.data),
  public: () => get("/settings/public"),
};

export const auditService = {
  list: (params) => get("/admin/audit-logs", params),
  actions: () => get("/admin/audit-logs/actions"),
};

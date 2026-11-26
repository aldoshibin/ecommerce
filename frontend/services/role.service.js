import api from "@/lib/api";

export const roleService = {
  list: () => api.get("/admin/roles").then((r) => r.data),
  permissions: () => api.get("/admin/permissions").then((r) => r.data),
  options: () => api.get("/admin/roles/options").then((r) => r.data),
  create: (payload) => api.post("/admin/roles", payload).then((r) => r.data),
  update: (roleId, payload) => api.patch(`/admin/roles/${roleId}`, payload).then((r) => r.data),
  remove: (roleId) => api.delete(`/admin/roles/${roleId}`),
  setPermissions: (roleId, codes) =>
    api.put(`/admin/roles/${roleId}/permissions`, { permission_codes: codes }).then((r) => r.data),
};

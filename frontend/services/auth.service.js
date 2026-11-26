import api, { refreshSession } from "@/lib/api";

export const authService = {
  register: (payload) => api.post("/auth/register", payload).then((r) => r.data),
  login: (payload) => api.post("/auth/login", payload).then((r) => r.data),
  refresh: () => refreshSession(),
  logout: () => api.post("/auth/logout").then((r) => r.data),
  logoutAll: () => api.post("/auth/logout-all").then((r) => r.data),
  me: () => api.get("/auth/me").then((r) => r.data),
  changePassword: (payload) => api.post("/auth/change-password", payload).then((r) => r.data),
};

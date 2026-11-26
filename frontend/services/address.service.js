import api from "@/lib/api";

const BASE = "/account/addresses";

export const addressService = {
  list: () => api.get(BASE).then((r) => r.data),
  get: (id) => api.get(`${BASE}/${id}`).then((r) => r.data),
  create: (payload) => api.post(BASE, payload).then((r) => r.data),
  update: (id, payload) => api.patch(`${BASE}/${id}`, payload).then((r) => r.data),
  setDefault: (id) => api.post(`${BASE}/${id}/default`).then((r) => r.data),
  remove: (id) => api.delete(`${BASE}/${id}`),
};

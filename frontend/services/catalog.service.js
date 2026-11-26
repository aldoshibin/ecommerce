import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const upload = (url, field, files) => {
  const form = new FormData();
  for (const f of [].concat(files)) form.append(field, f);
  return api.post(url, form, { headers: { "Content-Type": "multipart/form-data" } }).then((r) => r.data);
};

export const categoryService = {
  tree: (params) => get("/admin/categories", params),
  create: (payload) => api.post("/admin/categories", payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/admin/categories/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/categories/${id}`),
  uploadImage: (id, file) => upload(`/admin/categories/${id}/image`, "file", file),
};

export const brandService = {
  list: (params) => get("/admin/brands", params),
  all: () => get("/admin/brands/options"), // every brand, unpaginated, for dropdowns
  create: (payload) => api.post("/admin/brands", payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/admin/brands/${id}`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/brands/${id}`),
  uploadLogo: (id, file) => upload(`/admin/brands/${id}/logo`, "file", file),
};

export const productService = {
  options: () => get("/admin/catalog/options"),
  list: (params) => get("/admin/products", params),
  get: (id) => get(`/admin/products/${id}`),
  create: (payload) => api.post("/admin/products", payload).then((r) => r.data),
  update: (id, payload) => api.patch(`/admin/products/${id}`, payload).then((r) => r.data),
  setStatus: (id, payload) => api.patch(`/admin/products/${id}/status`, payload).then((r) => r.data),
  remove: (id) => api.delete(`/admin/products/${id}`),
  pricePreview: (payload) => api.post("/admin/products/price-preview", payload).then((r) => r.data),
  priceHistory: (id) => get(`/admin/products/${id}/price-history`),
  addVariant: (id, payload) => api.post(`/admin/products/${id}/variants`, payload).then((r) => r.data),
  updateVariant: (id, vid, payload) => api.patch(`/admin/products/${id}/variants/${vid}`, payload).then((r) => r.data),
  removeVariant: (id, vid) => api.delete(`/admin/products/${id}/variants/${vid}`).then((r) => r.data),
  uploadImages: (id, files) => upload(`/admin/products/${id}/images`, "files", files),
  updateImage: (id, imageId, payload) => api.patch(`/admin/products/${id}/images/${imageId}`, payload).then((r) => r.data),
  reorderImages: (id, image_ids) => api.put(`/admin/products/${id}/images/order`, { image_ids }).then((r) => r.data),
  removeImage: (id, imageId) => api.delete(`/admin/products/${id}/images/${imageId}`).then((r) => r.data),
};

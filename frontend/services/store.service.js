import api from "@/lib/api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);

/** Public storefront. All prices arrive computed by the server for the current shopper. */
export const storeService = {
  home: () => get("/store/home"),
  categories: () => get("/store/categories"),
  products: (params) => get("/store/products", params),
  suggest: (q) => get("/store/search/suggest", { q }),
  product: (slug) => get(`/store/products/${encodeURIComponent(slug)}`),
  cards: (ids) => get("/store/cards", { ids: ids.join(",") }),
  compare: (ids) => get("/store/compare", { ids: ids.join(",") }),
  page: (slug) => get(`/store/pages/${encodeURIComponent(slug)}`),
  publicSettings: () => get("/settings/public"),
  reviews: (slug, params) => get(`/store/products/${encodeURIComponent(slug)}/reviews`, params),
  saveReview: (slug, payload) => api.put(`/store/products/${encodeURIComponent(slug)}/reviews`, payload).then((r) => r.data),
  deleteReview: (slug) => api.delete(`/store/products/${encodeURIComponent(slug)}/reviews`),
};

/** Signed-in customers. */
export const shopperService = {
  wishlist: () => get("/account/wishlist"),
  addToWishlist: (slug) => api.put(`/account/wishlist/${encodeURIComponent(slug)}`).then((r) => r.data),
  removeFromWishlist: (productId) => api.delete(`/account/wishlist/${productId}`).then((r) => r.data),
  recent: () => get("/account/recently-viewed"),
  recordView: (slug) => api.post(`/account/recently-viewed/${encodeURIComponent(slug)}`),
  clearRecent: () => api.delete("/account/recently-viewed"),
};

/** Staff: banners, pages, reviews (content.manage). */
export const contentAdminService = {
  banners: () => get("/admin/banners"),
  createBanner: (payload) => api.post("/admin/banners", payload).then((r) => r.data),
  updateBanner: (id, payload) => api.put(`/admin/banners/${id}`, payload).then((r) => r.data),
  bannerImage: (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/admin/banners/${id}/image`, fd, { headers: { "Content-Type": "multipart/form-data" } }).then((r) => r.data);
  },
  deleteBanner: (id) => api.delete(`/admin/banners/${id}`),
  pages: () => get("/admin/pages"),
  page: (slug) => get(`/admin/pages/${slug}`),
  savePage: (slug, payload) => api.put(`/admin/pages/${slug}`, payload).then((r) => r.data),
  reviews: (params) => get("/admin/reviews", params),
  moderate: (id, payload) => api.post(`/admin/reviews/${id}/moderate`, payload).then((r) => r.data),
};

export const SORT_OPTIONS = [
  { value: "popular", label: "Popular" },
  { value: "relevance", label: "Best match", searchOnly: true },
  { value: "price_asc", label: "Price: low to high" },
  { value: "price_desc", label: "Price: high to low" },
  { value: "discount", label: "Biggest discount" },
  { value: "rating", label: "Top rated" },
  { value: "newest", label: "Newest" },
  { value: "name", label: "Name A–Z" },
];

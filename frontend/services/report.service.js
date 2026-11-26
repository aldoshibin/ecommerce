import api from "@/lib/api";
import { downloadFile } from "@/lib/download";

const data = (p) => p.then((r) => r.data);
const clean = (params) => Object.fromEntries(Object.entries(params || {}).filter(([, v]) => v !== "" && v != null));

/** Staff: dashboard figures and reports. Every number is calculated by the API. */
export const reportService = {
  dashboard: () => data(api.get("/admin/dashboard")),
  catalogue: () => data(api.get("/admin/reports")),
  run: (key, params) => data(api.get(`/admin/reports/${key}`, { params: clean(params) })),
  export: (key, format, params) => {
    const q = new URLSearchParams(clean({ ...params, format })).toString();
    return downloadFile(`/admin/reports/${key}/export?${q}`, `${key}-report.${format}`);
  },
};

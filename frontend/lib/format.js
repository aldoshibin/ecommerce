const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

// The API returns naive UTC timestamps; mark them as UTC so they render in local time.
function parse(value) {
  if (!value) return null;
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`);
}

export const formatDate = (v) => (v ? dateFmt.format(parse(v)) : "—");
export const formatDateTime = (v) => (v ? dateTimeFmt.format(parse(v)) : "—");

export function formatRelative(v) {
  if (!v) return "Never";
  const diff = (Date.now() - parse(v).getTime()) / 1000;
  if (diff < 60) return "Just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} d ago`;
  return formatDate(v);
}

export const ROLE_LABEL = { super_admin: "Super Admin", admin: "Admin", customer: "Customer" };

/** Absolute URL for a file served by the API (e.g. /uploads/branding/x.png). */
export function mediaUrl(path) {
  if (!path) return "";
  if (/^https?:\/\//.test(path)) return path;
  const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";
  return new URL(path, api).toString();
}

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Formats a money string from the API ("1180.00") for display. Never used for calculations. */
export function formatMoney(value) {
  if (value === null || value === undefined || value === "") return "—";
  return inr.format(Number(value));
}

/** "20.000" → "20", "12.750" → "12.75" */
export function formatQty(value) {
  if (value === null || value === undefined || value === "") return "—";
  return String(Number(value));
}

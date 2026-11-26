/** @type {import('next').NextConfig} */

// Security headers for every page. The Content-Security-Policy allows only this site, our API (for data and
// product images) and Razorpay's checkout (script, frames, form posts) — anything else injected into a page is blocked.
const dev = process.env.NODE_ENV !== "production";
const apiOrigin = (() => {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").origin;
  } catch {
    return "";
  }
})();
const razorpay = "https://checkout.razorpay.com https://api.razorpay.com";
const csp = [
  "default-src 'self'",
  // Next.js inlines small bootstrap scripts; 'unsafe-eval' only for the development server's hot reload
  `script-src 'self' 'unsafe-inline' ${dev ? "'unsafe-eval' " : ""}https://checkout.razorpay.com`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: ${apiOrigin} https://*.razorpay.com`,
  "font-src 'self' data:",
  `connect-src 'self' ${apiOrigin} https://*.razorpay.com${dev ? " ws: wss:" : ""}`,
  `frame-src ${razorpay}`,
  `form-action 'self' ${razorpay}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "object-src 'none'",
  ...(apiOrigin.startsWith("https://") ? ["upgrade-insecure-requests"] : []),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(self \"https://checkout.razorpay.com\")" },
];

const nextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;

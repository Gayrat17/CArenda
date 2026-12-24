import type { NextConfig } from "next";
import path from "path";

const BACKEND_INTERNAL_URL =
  process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  skipTrailingSlashRedirect: true,
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  devIndicators: false,
  experimental: {
    // Every page is a client component: this check only filled the development log with false errors
    instantInsights: { validationLevel: "manual-warning" },
  },
  allowedDevOrigins: [
    "*.trycloudflare.com",
    "localhost:3000",
    "127.0.0.1:3000",
    "localhost:*",
    "127.0.0.1:*",
    "192.168.*",
  ],
  turbopack: {
    root: path.resolve(__dirname, ".."),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*/",
        destination: `${BACKEND_INTERNAL_URL}/api/v1/:path*/`,
      },
      {
        source: "/api/v1/:path*",
        destination: `${BACKEND_INTERNAL_URL}/api/v1/:path*/`,
      },
      {
        // Uploaded files (e.g. the Paynet QR image) are served by Django.
        source: "/media/:path*",
        destination: `${BACKEND_INTERNAL_URL}/media/:path*`,
      },
    ];
  },
};

export default nextConfig;

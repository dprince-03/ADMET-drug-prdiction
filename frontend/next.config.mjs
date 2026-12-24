/**
 * Next.js configuration.
 *
 * Deliberately almost empty. Two things are load-bearing, and both are absences:
 *
 *   1. There are NO `rewrites` tunnelling /api/* to the backend. 10-SERVING §8 rules this out:
 *      proxying hides CORS problems in development that then surface in production, and it routes
 *      every call through the frontend host for nothing. The browser talks to the backend's real
 *      origin, in development and in production alike.
 *
 *   2. No TypeScript, anywhere (CR-8). There is no `typescript` block because there is no
 *      tsconfig.json — `jsconfig.json` carries the path alias instead.
 *
 * No webpack config either: Next 16 builds with Turbopack by default, and RDKit.js is loaded as a
 * plain <script> from /public rather than imported, so the bundler never sees it.
 *
 * @type {import('next').NextConfig}
 */
const nextConfig = {
  reactStrictMode: true,
  turbopack: {},
};

export default nextConfig;

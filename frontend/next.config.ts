import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The repo root has its own package-lock.json (root package.json pins the
  // Supabase CLI as a devDependency for local Auth - see README.md "Local
  // Supabase Auth" / docs/adr/0003-local-supabase-auth.md), which Next.js's
  // workspace-root auto-detection otherwise flags as an ambiguous multi-
  // lockfile setup. This app's own root is always this directory.
  turbopack: {
    root: path.join(__dirname),
  },
  experimental: {
    serverActions: {
      // Server Actions default to a 1MB body limit. The flight upload action
      // (src/app/(app)/jobs/[jobId]/actions.ts) forwards a KML/KMZ file, so
      // this must be >= the backend's MAX_UPLOAD_SIZE_BYTES (200MB,
      // backend/app/flights/ingestion/service.py), plus multipart overhead.
      bodySizeLimit: "205mb",
    },
  },
};

export default nextConfig;

import type { NextConfig } from "next";

const nextConfig: NextConfig = {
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

import type { NextConfig } from "next";

const apiPath = "/api/:path*";

export default function nextConfig(): NextConfig {
  const vercelEnvironment = process.env.VERCEL_ENV;
  const stagingOrigin = vercelEnvironment === "production" ? undefined : process.env.STAGING_API_ORIGIN;

  const config: NextConfig = {
    transpilePackages: ["@knowledge-agent/ui", "@knowledge-agent/api-client"],
    env: {
      NEXT_PUBLIC_API_URL: stagingOrigin || vercelEnvironment === "preview"
        ? ""
        : process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
    },
  };

  if (!stagingOrigin) return config;

  const upstream = URL.parse(stagingOrigin);
  const localHttp = !vercelEnvironment && upstream?.protocol === "http:"
    && ["localhost", "127.0.0.1", "[::1]"].includes(upstream.hostname);
  if (!upstream || (upstream.protocol !== "https:" && !localHttp)
    || upstream.username || upstream.password || upstream.pathname !== "/" || upstream.search || upstream.hash) {
    throw new Error("STAGING_API_ORIGIN must be an HTTPS origin without credentials, path, query or fragment (loopback HTTP is allowed locally).");
  }

  return {
    ...config,
    async rewrites() {
      return [{ source: apiPath, destination: `${upstream.origin}${apiPath}` }];
    },
  };
}

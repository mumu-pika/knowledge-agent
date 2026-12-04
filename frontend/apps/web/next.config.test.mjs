import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import nextConfig from "./next.config.ts";

const envNames = ["NEXT_PUBLIC_API_URL", "STAGING_API_ORIGIN", "VERCEL_ENV"];
const originalEnv = Object.fromEntries(envNames.map((name) => [name, process.env[name]]));

beforeEach(() => {
  for (const name of envNames) delete process.env[name];
});

afterEach(() => {
  for (const name of envNames) {
    if (originalEnv[name] === undefined) delete process.env[name];
    else process.env[name] = originalEnv[name];
  }
});

test("forwards preview API calls to the configured origin", async () => {
  process.env.VERCEL_ENV = "preview";
  process.env.STAGING_API_ORIGIN = "https://staging-api.example.test/";
  process.env.NEXT_PUBLIC_API_URL = "https://other-api.example.test";
  const config = nextConfig();
  assert.equal(config.env.NEXT_PUBLIC_API_URL, "");
  assert.deepEqual(await config.rewrites(), [
    { source: "/api/:path*", destination: "https://staging-api.example.test/api/:path*" },
  ]);
});

test("an unconfigured preview stays on its own origin", async () => {
  process.env.VERCEL_ENV = "preview";
  process.env.NEXT_PUBLIC_API_URL = "https://other-api.example.test";
  const config = nextConfig();
  assert.equal(config.env.NEXT_PUBLIC_API_URL, "");
  assert.equal(config.rewrites, undefined);
});

test("local and Vercel production builds preserve their direct API settings", () => {
  assert.equal(nextConfig().env.NEXT_PUBLIC_API_URL, "http://localhost:8000");
  process.env.VERCEL_ENV = "production";
  process.env.STAGING_API_ORIGIN = "https://staging-api.example.test";
  process.env.NEXT_PUBLIC_API_URL = "https://api.example.test";
  const config = nextConfig();
  assert.equal(config.env.NEXT_PUBLIC_API_URL, "https://api.example.test");
  assert.equal(config.rewrites, undefined);
});

test("allows a loopback HTTP origin for local verification", async () => {
  process.env.STAGING_API_ORIGIN = "http://127.0.0.1:8080";
  const config = nextConfig();
  assert.equal(config.env.NEXT_PUBLIC_API_URL, "");
  assert.equal((await config.rewrites())[0].destination, "http://127.0.0.1:8080/api/:path*");
});

test("rejects invalid origins and disallows plain HTTP on a hosted preview", () => {
  process.env.VERCEL_ENV = "preview";
  for (const value of [
    "not-a-url",
    "http://api.example.test",
    "http://localhost:8080",
    "https://user:password@api.example.test",
    "https://api.example.test/path",
    "https://api.example.test/?query=1",
    "https://api.example.test/#fragment",
  ]) {
    process.env.STAGING_API_ORIGIN = value;
    assert.throws(nextConfig, /STAGING_API_ORIGIN must be an HTTPS origin/);
  }
});

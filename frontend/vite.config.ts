import { defineConfig, type PluginOption } from "vite";
import react from "@vitejs/plugin-react";
import fs from "fs";
import path from "path";

const certsDir = path.resolve(__dirname, "../backend/certs");
const certExists = fs.existsSync(path.join(certsDir, "localhost.pem"));

// `npm run dev:mock` serves a fake API from dev/mock-api.mjs instead of
// proxying to a backend. It is only imported here, at dev time, so it never
// reaches the production bundle.
const useMock = process.env.MOCK_API === "1";

export default defineConfig(async () => {
  const plugins: PluginOption[] = [react()];
  if (useMock) {
    const { mockApiPlugin } = await import("./dev/mock-api.mjs");
    plugins.push(mockApiPlugin());
  }

  return {
    plugins,
    // pixelkit's pictures and fonts stay files: the CSP has no `data:`.
    build: { assetsInlineLimit: 0 },
    server: {
      port: Number(process.env.PORT) || 5173,
      https:
        certExists && !useMock
          ? {
              cert: fs.readFileSync(path.join(certsDir, "localhost.pem")),
              key: fs.readFileSync(path.join(certsDir, "localhost-key.pem")),
            }
          : undefined,
      proxy: useMock
        ? undefined
        : {
            "/api": {
              target: "http://127.0.0.1:8000",
              rewrite: (p: string) => p.replace(/^\/api/, ""),
            },
            "/health": "http://127.0.0.1:8000",
          },
    },
  };
});
